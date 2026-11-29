Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$settings = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot 'settings.json') | ConvertFrom-Json
$companion = Join-Path $PSScriptRoot 'windows_companion.py'
$icon = New-Object System.Windows.Forms.NotifyIcon
$menu = New-Object System.Windows.Forms.ContextMenuStrip
$review = $menu.Items.Add('Review pending desktop actions')
$start = $menu.Items.Add('Enable microphone for Hey Jarvis')
$stop = $menu.Items.Add('Stop microphone')
$exitItem = $menu.Items.Add('Quit')
$icon.ContextMenuStrip = $menu
$icon.Icon = [System.Drawing.SystemIcons]::Information
$icon.Text = 'Jarvis - microphone off'
$icon.Visible = $true
$stop.Enabled = $false
$script:engine = $null
$script:running = $true
$source = 'DavethanJarvisWake'
$review.Add_Click({
    $quotedScript = '"' + $companion + '"'
    Start-Process -FilePath $settings.python -ArgumentList @('-I', $quotedScript, '--origin', $settings.origin, '--host', $settings.host) -WindowStyle Normal
})
function Stop-Microphone {
    if ($null -ne $script:engine) {
        Unregister-Event -SourceIdentifier $source -ErrorAction SilentlyContinue
        $script:engine.Dispose()
        $script:engine = $null
    }
    Get-Event -SourceIdentifier $source -ErrorAction SilentlyContinue | Remove-Event
    $icon.Icon = [System.Drawing.SystemIcons]::Information
    $icon.Text = 'Jarvis - microphone off'
    $start.Enabled = $true
    $stop.Enabled = $false
}
$start.Add_Click({
    if ($null -ne $script:engine) { return }
    try {
        Add-Type -AssemblyName System.Speech
        $script:engine = New-Object System.Speech.Recognition.SpeechRecognitionEngine
        $builder = New-Object System.Speech.Recognition.GrammarBuilder
        $builder.Culture = $script:engine.RecognizerInfo.Culture
        $builder.Append('Hey Jarvis')
        $grammar = New-Object System.Speech.Recognition.Grammar -ArgumentList $builder
        $script:engine.LoadGrammar($grammar)
        Register-ObjectEvent -InputObject $script:engine -EventName SpeechRecognized -SourceIdentifier $source | Out-Null
        $icon.Icon = [System.Drawing.SystemIcons]::Warning
        $icon.Text = 'Jarvis - microphone listening'
        $start.Enabled = $false
        $stop.Enabled = $true
        $script:engine.SetInputToDefaultAudioDevice()
        $script:engine.RecognizeAsync([System.Speech.Recognition.RecognizeMode]::Multiple)
        $icon.ShowBalloonTip(3500, 'Jarvis microphone is on', 'Listening locally for Hey Jarvis. Use the tray menu to stop.', 'Info')
    } catch {
        Stop-Microphone
        $icon.ShowBalloonTip(3500, 'Microphone unavailable', 'Check Windows speech and microphone settings.', 'Warning')
    }
})
$stop.Add_Click({ Stop-Microphone })
$exitItem.Add_Click({ $script:running = $false })
try {
    while ($script:running) {
        [System.Windows.Forms.Application]::DoEvents()
        $event = Get-Event -SourceIdentifier $source -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($null -ne $event) {
            Remove-Event -EventIdentifier $event.EventIdentifier
            if ($event.SourceEventArgs.Result.Confidence -ge 0.75) {
                Stop-Microphone
                $icon.ShowBalloonTip(4500, 'Hey Jarvis detected', 'Microphone is off. Open the tray menu to review desktop requests.', 'Info')
            }
        }
        Start-Sleep -Milliseconds 75
    }
} finally {
    Stop-Microphone
    $icon.Visible = $false
    $icon.Dispose()
    $menu.Dispose()
}
