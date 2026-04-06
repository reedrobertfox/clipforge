from enum import Enum


class SourceType(str, Enum):
    URL = "url"
    LOCAL = "local"


class JobStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
