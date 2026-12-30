"""Opt-in encrypted login, bound to the same saved Dify origin and version."""
import asyncio,weakref,hashlib
from datetime import datetime,timezone

EMAIL='console_login_email';PASSWORD='console_login_password';BINDING='console_login_binding'
RECEIPT='console_renewal_receipt'
REASONS=('token_expired','token_missing','http_401_get','http_401_non_get')
BOUNDARIES={
    'token_expired':'renewed_before_dispatch',
    'token_missing':'renewed_before_dispatch',
    'http_401_get':'get_reread_once_after_renewal',
    'http_401_non_get':'write_not_resent',
}
_locks=weakref.WeakKeyDictionary()


def renewal_public(env):
    """Allowlisted view of the last completed automatic renewal; never echoes stored extras."""
    if not isinstance(env,dict) or env.get('console_login_blocked'):
        return None
    row=env.get(RECEIPT)
    if not isinstance(row,dict) or set(row)!={'mode','reason','completed_at','same_workspace','credentials_updated'}:
        return None
    if (row.get('mode')!='automatic' or row.get('same_workspace') is not True
            or row.get('credentials_updated') is not True):
        return None
    reason=row.get('reason')
    if not isinstance(reason,str) or reason not in REASONS:return None
    raw=row.get('completed_at');checked=env.get('console_checked_at')
    if not isinstance(raw,str) or not isinstance(checked,str) or raw!=checked or len(raw)>64:
        return None
    try:
        at=datetime.fromisoformat(raw)
        if at.tzinfo is None or at.utcoffset() is None:return None
    except (ValueError,TypeError):return None
    return {'reason':reason,'completed_at':at.isoformat(),'automatic':True,
            'same_workspace_credentials_updated':True,'boundary':BOUNDARIES[reason],
            'original_write_replayed':False,'execution_result_claimed':False}


def available(store,env):
    binding=env.get(BINDING)
    return (not env.get('console_login_blocked') and isinstance(binding,dict)
            and all(binding.get(k)==env.get(k) for k in ('base_url','version'))
            and isinstance(binding.get('workspace_id'),str) and bool(binding['workspace_id'])
            and binding['workspace_id']==env.get('console_workspace_id')
            and env.get('version')=='1.17.1'
            and store.has_secret(env['id'],EMAIL) and store.has_secret(env['id'],PASSWORD))


async def refresh(client,rejected_token,reason='token_expired'):
    from .dify import DifyError
    if reason not in REASONS:reason='token_expired'
    store=client.store;env=client.env
    mismatch='管理连接或凭据已变化，当前请求已停止，请核对当前连接状态；未替换凭据、未暂停自动登录或重发原操作。'
    loop=asyncio.get_running_loop();locks=_locks.setdefault(loop,{})
    lock=locks.setdefault((str(store.path.resolve()),env['id']),asyncio.Lock())
    client.check_dispatch('reauth.before_lock')
    async with lock:
        client.check_dispatch('reauth.lock_acquired')
        with store.lock:
            current=store.get('environment',env['id'])
            if not current or any(current.get(k)!=env.get(k) for k in ('base_url','version','connection_revision')):
                raise DifyError(mismatch,code='environment_changed')
            if not available(store,current):
                raise DifyError('管理令牌不可用，且此原环境没有已授权保存的登录资料。请在 Sierra 环境中连接一次并选择加密保存。')
            token=store.secret(env['id'],'console_token')
            if token and token!=rejected_token:
                return  # Another caller already replaced this credential.
            csrf=store.secret(env['id'],'csrf_token')
            email,password=store.secret(env['id'],EMAIL),store.secret(env['id'],PASSWORD)
            secret_stamp=hashlib.sha256((email+'\0'+password).encode()).digest()
            stamp=current.copy()
        def unchanged():
            # Callers hold store.lock; check source/authorization before credentials.
            if store.get('environment',env['id'])!=stamp or not available(store,stamp):
                return False
            latest_secrets=hashlib.sha256((store.secret(env['id'],EMAIL)+'\0'+store.secret(env['id'],PASSWORD)).encode()).digest()
            return (latest_secrets==secret_stamp
                    and store.secret(env['id'],'console_token')==token
                    and store.secret(env['id'],'csrf_token')==csrf)
        try:
            client.check_dispatch('reauth.before_login')
            tokens=await client.login(email,password)
            client.check_dispatch('reauth.after_login')
            if await client.login_workspace(tokens)!=stamp[BINDING]['workspace_id']:
                raise DifyError('新登录的工作空间与保存授权不同，未替换凭据或派发原操作。', code='workspace_mismatch')
            client.check_dispatch('reauth.before_commit')
        except DifyError as exc:
            from .console_failures import record, error_message, code
            with store.lock:
                if not unchanged():
                    raise DifyError(mismatch,code='environment_changed') from None
                record(store, stamp, exc, automatic=True)
            raise DifyError('自动登录未成功，已暂停此环境的自动登录；没有重试或重发原操作。' + error_message(exc), code=code(exc), http_status=exc.http_status) from None
        finally:
            email=password=''
        with store.lock:
            if not unchanged():
                raise DifyError(mismatch,code='environment_changed')
            current=store.get('environment',env['id'])
            current.pop('console_failure_id',None)
            current['console_auth_mode']='email_password'
            checked=datetime.now(timezone.utc).isoformat()
            current['console_checked_at']=checked
            current[RECEIPT]={'mode':'automatic','reason':reason,'completed_at':checked,
                              'same_workspace':True,'credentials_updated':True}
            current.setdefault('capabilities',{})['console']='verified'
            store.put_with_secrets('environment',env['id'],current,tokens)
