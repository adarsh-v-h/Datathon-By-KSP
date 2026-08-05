from db.connection_real import create_pool, close_pool, get_pool, execute_write

__all__ = ["create_pool", "close_pool", "get_pool", "execute_write", "execute_query", "execute_batch_queries"]



# CONTRACT
# takes:  sql (str) — SELECT query to execute,
#          params (tuple) — parameterized query values
# returns: (list[dict]) — list of row dicts (column_name → value)
# raises:  RuntimeError — when query execution fails
async def execute_query(sql: str, params: tuple = ()) -> list[dict]:
    """Execute a query directly against MySQL."""
    # 1. Try to serve from local in-memory lookup cache first
    from db.lookup_cache import intercept_lookup_query
    cached_result = intercept_lookup_query(sql, params)
    if cached_result is not None:
        return cached_result

    # 2. Direct execution (zero gRPC socket / JSON serialization overhead)
    from db.connection_real import execute_query as execute_query_real
    return await execute_query_real(sql, params)


async def execute_batch_queries(queries: list[tuple[str, tuple]]) -> list[list[dict]]:
    """
    Execute a batch of (sql, params) tuples via direct connection execution.
    Returns a list of result row lists matching the input order.
    """
    if not queries:
        return []

    from db.connection_real import execute_query as execute_query_real
    results = []
    for sql, params in queries:
        rows = await execute_query_real(sql, params)
        results.append(rows)
    return results





class AsyncBatchQueryQueue:
    def __init__(self, window_ms: float = 5.0, max_batch_size: int = 20):
        self._window_sec = window_ms / 1000.0
        self._max_batch_size = max_batch_size
        self._queue = []
        self._timer_task = None

    async def add(self, sql: str, params: tuple):
        import asyncio
        loop = asyncio.get_running_loop()
        future = loop.create_future()
        self._queue.append((sql, params, future))

        if len(self._queue) >= self._max_batch_size:
            if self._timer_task and not self._timer_task.done():
                self._timer_task.cancel()
            self._timer_task = None
            asyncio.create_task(self._flush())
        elif self._timer_task is None:
            self._timer_task = asyncio.create_task(self._wait_and_flush())

        return await future

    async def _wait_and_flush(self):
        import asyncio
        await asyncio.sleep(self._window_sec)
        self._timer_task = None
        await self._flush()

    async def _flush(self):
        if not self._queue:
            return
        batch = self._queue[:self._max_batch_size]
        self._queue = self._queue[self._max_batch_size:]

        queries = [(item[0], item[1]) for item in batch]
        futures = [item[2] for item in batch]

        try:
            results = await execute_batch_queries(queries)
            for fut, res in zip(futures, results):
                if not fut.done():
                    fut.set_result(res)
        except Exception as e:
            for fut in futures:
                if not fut.done():
                    fut.set_exception(e)
