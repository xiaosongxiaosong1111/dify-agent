"""Task pause checks for publication and runtime-key preparation/confirmation."""


class DispatchPaused(Exception):
    """Stop further dispatch after the admitted task pauses; never an auth failure."""
    def __init__(self, message):
        super().__init__(message)
        self.message = message


class DispatchGuard:
    def __init__(self, store, task, message):
        self._store = store
        self._task_id = task.get('id')
        self._generation = task.get('pause_generation', 0)
        self._admitted_paused = task.get('status') == 'paused'
        self.message = message

    def paused(self):
        with self._store.lock:
            current = self._store.get('task', self._task_id)
        return (not isinstance(current, dict)
                or current.get('id') != self._task_id
                or current.get('pause_generation', 0) != self._generation
                or (current.get('status') == 'paused' and not self._admitted_paused))

    def check(self, stage=None):
        if self.paused():
            raise DispatchPaused(self.message)

    def install(self, client):
        setter = getattr(client, 'set_dispatch_guard', None)
        if callable(setter):
            setter(self.check)
        return client
