"""Administrator-only user directory and role changes."""
from typing import Literal

from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel


class RoleChange(BaseModel):
    role: Literal['admin', 'leadership', 'employee']


def install(m):
    @m.app.get('/api/admin/users')
    def users(after: int = Query(default=0, ge=0), u=Depends(m.perm('manage'))):
        with m.db() as db:
            return [dict(row) for row in db.execute('''SELECT id,email,role,active
                FROM users WHERE id>? ORDER BY id LIMIT 100''', (after,))]

    @m.app.patch('/api/admin/users/{user_id}/role')
    def change_role(user_id: int, change: RoleChange, u=Depends(m.perm('manage'))):
        if user_id == u['id']:
            raise HTTPException(409, 'An administrator cannot change their own role')
        with m.db() as db:
            query = 'SELECT id,role,active FROM users WHERE id IN (?,?) ORDER BY id'
            if getattr(db, 'dialect', '') == 'postgresql':
                query += ' FOR UPDATE'
            else:
                db.execute('BEGIN IMMEDIATE')
            rows = {row['id']: row for row in db.execute(query, (u['id'], user_id))}
            caller = rows.get(u['id'])
            if not caller or not caller['active'] or caller['role'] != 'admin':
                raise HTTPException(403, 'Permission denied')
            target = rows.get(user_id)
            if not target:
                raise HTTPException(404, 'User not found')
            if target['role'] == change.role:
                return {'id': user_id, 'role': change.role, 'changed': False}
            db.execute('UPDATE users SET role=? WHERE id=?', (change.role, user_id))
            db.execute('DELETE FROM sessions WHERE user_id=?', (user_id,))
            m.audit(db, u['id'], 'user.role_changed', {
                'user_id': user_id, 'before': target['role'], 'after': change.role,
            })
        return {'id': user_id, 'role': change.role, 'changed': True}
