"""Thin, retrying wrapper around the Google Tasks API."""

from __future__ import annotations

import time
from typing import Any, Callable, Dict, List, Optional

from things_sync.google.google_task import (
    STATUS_COMPLETED,
    STATUS_OPEN,
    GoogleTask,
    contentToApiBody,
    googleTaskFromApi,
)
from things_sync.sync_error import SyncError

PAGE_SIZE: int = 100
MAX_ATTEMPTS: int = 5
RETRY_STATUSES: List[int] = [429, 500, 502, 503, 504]
RATE_LIMIT_WORDS: List[str] = ["rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded"]


def httpStatusOf(error: Exception) -> int:
    """Return the HTTP status of a googleapiclient error, or 0 for anything else."""
    response: Any = getattr(error, "resp", None)
    status: Any = getattr(response, "status", 0)
    return int(status) if status else 0


def isRetryable(error: Exception) -> bool:
    status: int = httpStatusOf(error)
    if status in RETRY_STATUSES:
        return True
    if status == 403:
        return any(word in str(error) for word in RATE_LIMIT_WORDS)
    return status == 0 and isinstance(error, (ConnectionError, TimeoutError, OSError))


def toSyncError(error: Exception, what: str) -> SyncError:
    """Translate an API failure into a message that says what to do."""
    status: int = httpStatusOf(error)
    if type(error).__name__ == "RefreshError" or status == 401:
        return SyncError("reauth_required", "Google sign-in has expired or was revoked. Sign in again.")
    if status == 404:
        return SyncError("not_found", "Google could not find the " + what + " (it may have been deleted).")
    if status == 412:
        return SyncError("google_conflict", "The " + what + " changed on Google while it was being updated.")
    if status == 0:
        return SyncError("google_api", "Could not reach Google (" + type(error).__name__ + "). Check the connection.")
    code: str = "google_rejected" if status == 400 else "google_api"
    return SyncError(code, "Google rejected the request for the " + what + " (HTTP " + str(status) + ").")


class GoogleTasksClient:
    """All Google Tasks calls the syncer makes."""

    def __init__(self, service_factory: Callable[[], Any], sleeper: Callable[[float], None] = time.sleep) -> None:
        self.service_factory: Callable[[], Any] = service_factory
        self.sleeper: Callable[[float], None] = sleeper
        self.service: Optional[Any] = None
        self.request_count: int = 0

    def getService(self) -> Any:
        if self.service is None:
            try:
                self.service = self.service_factory()
            except SyncError:
                raise
            except Exception as error:
                raise toSyncError(error, "Google account")
        return self.service

    def execute(self, build_request: Callable[[Any], Any], what: str) -> Any:
        """Run one request with exponential backoff on throttling and server errors."""
        service: Any = self.getService()
        for attempt in range(MAX_ATTEMPTS):
            try:
                self.request_count += 1
                return build_request(service).execute()
            except SyncError:
                raise
            except Exception as error:
                if not isRetryable(error) or attempt == MAX_ATTEMPTS - 1:
                    raise toSyncError(error, what)
                self.sleeper(float(2 ** attempt))
        raise SyncError("google_api", "Google did not answer for the " + what + ".")

    def listTaskLists(self) -> List[Dict[str, str]]:
        task_lists: List[Dict[str, str]] = []
        page_token: Optional[str] = None
        while True:
            token: Optional[str] = page_token
            response: Dict[str, Any] = self.execute(
                lambda service: service.tasklists().list(maxResults=PAGE_SIZE, pageToken=token), "task lists"
            )
            for item in response.get("items", []):
                task_lists.append({"id": item["id"], "title": item.get("title", "")})
            page_token = response.get("nextPageToken")
            if not page_token:
                return task_lists

    def createTaskList(self, title: str) -> Dict[str, str]:
        response: Dict[str, Any] = self.execute(
            lambda service: service.tasklists().insert(body={"title": title}), "new task list"
        )
        return {"id": response["id"], "title": response.get("title", title)}

    def deleteTaskList(self, list_id: str) -> None:
        self.execute(lambda service: service.tasklists().delete(tasklist=list_id), "task list")

    def listTasks(self, list_id: str) -> List[GoogleTask]:
        """Return every task of a list, including completed, hidden and deleted ones."""
        tasks: List[GoogleTask] = []
        page_token: Optional[str] = None
        while True:
            token: Optional[str] = page_token
            response: Dict[str, Any] = self.execute(
                lambda service: service.tasks().list(
                    tasklist=list_id,
                    maxResults=PAGE_SIZE,
                    showCompleted=True,
                    showHidden=True,
                    showDeleted=True,
                    pageToken=token,
                ),
                "task list",
            )
            tasks.extend(googleTaskFromApi(item, list_id) for item in response.get("items", []))
            page_token = response.get("nextPageToken")
            if not page_token:
                return tasks

    def getTask(self, list_id: str, task_id: str) -> GoogleTask:
        response: Dict[str, Any] = self.execute(
            lambda service: service.tasks().get(tasklist=list_id, task=task_id), "task"
        )
        return googleTaskFromApi(response, list_id)

    def insertTask(
        self,
        list_id: str,
        content: Dict[str, Any],
        parent: Optional[str] = None,
        previous: Optional[str] = None,
        completed: bool = False,
    ) -> GoogleTask:
        """Create a task; with ``parent`` it becomes a subtask, placed after ``previous`` (or first)."""
        body: Dict[str, Any] = contentToApiBody(content)
        if completed:
            body["status"] = STATUS_COMPLETED
        arguments: Dict[str, Any] = {"tasklist": list_id, "body": body}
        if parent:
            arguments["parent"] = parent
        if previous:
            arguments["previous"] = previous
        response: Dict[str, Any] = self.execute(lambda service: service.tasks().insert(**arguments), "new task")
        return googleTaskFromApi(response, list_id)

    def patchTask(self, list_id: str, task_id: str, body: Dict[str, Any]) -> GoogleTask:
        response: Dict[str, Any] = self.execute(
            lambda service: service.tasks().patch(tasklist=list_id, task=task_id, body=body), "task"
        )
        return googleTaskFromApi(response, list_id)

    def updateContent(self, list_id: str, task_id: str, content: Dict[str, Any], reopen: bool = False) -> GoogleTask:
        body: Dict[str, Any] = contentToApiBody(content)
        if reopen:
            body["status"] = STATUS_OPEN
            body["completed"] = None
        return self.patchTask(list_id, task_id, body)

    def completeTask(self, list_id: str, task_id: str) -> GoogleTask:
        return self.patchTask(list_id, task_id, {"status": STATUS_COMPLETED})

    def moveTask(self, list_id: str, task_id: str, destination_list_id: str) -> GoogleTask:
        response: Dict[str, Any] = self.execute(
            lambda service: service.tasks().move(
                tasklist=list_id, task=task_id, destinationTasklist=destination_list_id
            ),
            "task",
        )
        return googleTaskFromApi(response, destination_list_id)

    def deleteTask(self, list_id: str, task_id: str) -> None:
        self.execute(lambda service: service.tasks().delete(tasklist=list_id, task=task_id), "task")
