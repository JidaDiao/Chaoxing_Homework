import logging
import asyncio
from typing import Optional

class QueueHandler(logging.Handler):
    def __init__(self, queue: asyncio.Queue):
        super().__init__()
        self.queue = queue

    def emit(self, record: logging.LogRecord):
        try:
            msg = self.format(record)
            self.queue.put_nowait(msg)
        except Exception:
            self.handleError(record)

class TaskLogger:
    def __init__(self):
        self._queues = {} # task_id -> asyncio.Queue

    def create_queue(self, task_id: str) -> asyncio.Queue:
        queue = asyncio.Queue()
        self._queues[task_id] = queue
        return queue

    def get_queue(self, task_id: str) -> Optional[asyncio.Queue]:
        return self._queues.get(task_id)

    def remove_queue(self, task_id: str):
        if task_id in self._queues:
            del self._queues[task_id]

# Global logger manager
task_logger = TaskLogger()
