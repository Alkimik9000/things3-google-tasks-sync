"""An in-memory Google Tasks service with the same call shape as the real client."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from tests.fakes.fake_http_error import FakeHttpError
from tests.fakes.fake_task_lists import FakeTaskLists
from tests.fakes.fake_tasks import FakeTasks

MAX_PAGE_SIZE: int = 100


class FakeGoogleService:
    """Behaves like Google where it matters: paging, hidden completed tasks, normalised fields."""

    def __init__(self) -> None:
        self.task_lists: List[Dict[str, str]] = []
        self.tasks_by_list: Dict[str, Dict[str, Dict[str, Any]]] = {}
        self.writes: List[str] = []
        self.fail_with: List[int] = []
        self.counter: int = 0
        self.clock: int = 0
        self.move_supported: bool = True

    def tasklists(self) -> FakeTaskLists:
        return FakeTaskLists(self)

    def tasks(self) -> FakeTasks:
        return FakeTasks(self)

    # ---- helpers used by the request objects ----------------------------------

    def tick(self) -> str:
        self.clock += 1
        return "2026-01-01T00:00:" + str(self.clock % 60).zfill(2) + "." + str(self.clock).zfill(6) + "Z"

    def addList(self, title: str) -> Dict[str, str]:
        self.counter += 1
        task_list: Dict[str, str] = {"id": "list" + str(self.counter), "title": title}
        self.task_lists.append(task_list)
        self.tasks_by_list[task_list["id"]] = {}
        return dict(task_list)

    def removeList(self, list_id: str) -> str:
        self.task_lists = [item for item in self.task_lists if item["id"] != list_id]
        self.tasks_by_list.pop(list_id, None)
        return ""

    def find(self, list_id: str, task_id: str) -> Dict[str, Any]:
        if list_id not in self.tasks_by_list or task_id not in self.tasks_by_list[list_id]:
            raise FakeHttpError(404)
        return self.tasks_by_list[list_id][task_id]

    def normalise(self, body: Dict[str, Any]) -> Dict[str, Any]:
        """Google stores a date-only due and trims trailing whitespace in notes."""
        cleaned: Dict[str, Any] = dict(body)
        if cleaned.get("due"):
            cleaned["due"] = cleaned["due"][:10] + "T00:00:00.000Z"
        if "notes" in cleaned and cleaned["notes"] is not None:
            cleaned["notes"] = cleaned["notes"].rstrip()
        return cleaned

    def childrenOf(self, list_id: str, parent_id: str) -> List[Dict[str, Any]]:
        children: List[Dict[str, Any]] = [
            resource for resource in self.tasks_by_list[list_id].values() if resource.get("parent") == parent_id
        ]
        return sorted(children, key=lambda resource: resource.get("position", ""))

    def place(self, list_id: str, resource: Dict[str, Any], previous: Optional[str]) -> None:
        """Without ``previous`` a new task goes first among its siblings; otherwise right after it."""
        siblings: List[Dict[str, Any]] = [
            other
            for other in self.tasks_by_list[list_id].values()
            if other.get("parent") == resource.get("parent") and other is not resource
        ]
        siblings.sort(key=lambda other: other.get("position", ""))
        index: int = 0
        if previous:
            ids: List[str] = [other["id"] for other in siblings]
            if previous not in ids:
                raise FakeHttpError(400)
            index = ids.index(previous) + 1
        siblings.insert(index, resource)
        for order, sibling in enumerate(siblings):
            sibling["position"] = str(order).zfill(20)

    def insert(
        self, list_id: str, body: Dict[str, Any], parent: Optional[str] = None, previous: Optional[str] = None
    ) -> Dict[str, Any]:
        if list_id not in self.tasks_by_list:
            raise FakeHttpError(404)
        if parent and (parent not in self.tasks_by_list[list_id] or self.tasks_by_list[list_id][parent].get("parent")):
            raise FakeHttpError(400)
        self.counter += 1
        resource: Dict[str, Any] = {"id": "g" + str(self.counter), "status": "needsAction", "etag": "e" + str(self.counter)}
        resource.update({key: value for key, value in self.normalise(body).items() if value is not None})
        resource["updated"] = self.tick()
        if parent:
            resource["parent"] = parent
        self.tasks_by_list[list_id][resource["id"]] = resource
        self.place(list_id, resource, previous)
        self.writes.append("insert")
        return dict(resource)

    def patch(self, list_id: str, task_id: str, body: Dict[str, Any]) -> Dict[str, Any]:
        resource: Dict[str, Any] = self.find(list_id, task_id)
        for key, value in self.normalise(body).items():
            if value is None:
                resource.pop(key, None)
            else:
                resource[key] = value
        if resource.get("status") == "needsAction":
            resource.pop("hidden", None)
        if body.get("status") == "completed":
            # Measured on the real service: completing a task completes its subtasks.
            for child in self.childrenOf(list_id, task_id):
                child["status"] = "completed"
        resource["updated"] = self.tick()
        self.writes.append("patch")
        return dict(resource)

    def move(self, list_id: str, task_id: str, destination: Optional[str]) -> Dict[str, Any]:
        if not self.move_supported:
            raise FakeHttpError(400)
        resource: Dict[str, Any] = self.find(list_id, task_id)
        if destination and destination != list_id:
            # Measured on the real service: subtasks travel with their task and keep their ids.
            for traveller in [resource] + self.childrenOf(list_id, task_id):
                del self.tasks_by_list[list_id][traveller["id"]]
                self.tasks_by_list[destination][traveller["id"]] = traveller
        resource["updated"] = self.tick()
        self.writes.append("move")
        return dict(resource)

    def delete(self, list_id: str, task_id: str) -> str:
        self.find(list_id, task_id)
        for child in self.childrenOf(list_id, task_id):
            del self.tasks_by_list[list_id][child["id"]]
        del self.tasks_by_list[list_id][task_id]
        self.writes.append("delete")
        return ""

    def page(
        self, list_id: str, max_results: int, show_completed: bool, show_hidden: bool, show_deleted: bool, token: Optional[str]
    ) -> Dict[str, Any]:
        if list_id not in self.tasks_by_list:
            raise FakeHttpError(404)
        visible: List[Dict[str, Any]] = []
        for resource in self.tasks_by_list[list_id].values():
            if resource.get("hidden") and not show_hidden:
                continue
            if resource.get("status") == "completed" and not show_completed:
                continue
            if resource.get("deleted") and not show_deleted:
                continue
            visible.append(dict(resource))
        size: int = max(1, min(max_results, MAX_PAGE_SIZE))
        start: int = int(token) if token else 0
        response: Dict[str, Any] = {"items": visible[start : start + size]}
        if start + size < len(visible):
            response["nextPageToken"] = str(start + size)
        return response

    # ---- things a person does on their phone ----------------------------------

    def addOnPhone(self, list_id: str, title: str, notes: str = "", due: Optional[str] = None) -> str:
        resource: Dict[str, Any] = self.insert(list_id, {"title": title, "notes": notes, "due": due})
        self.writes.pop()
        return resource["id"]

    def editOnPhone(self, list_id: str, task_id: str, **changes: Any) -> None:
        self.patch(list_id, task_id, changes)
        self.writes.pop()

    def completeOnPhone(self, list_id: str, task_id: str) -> None:
        """Tasks checked off in Google's own apps become hidden."""
        resource: Dict[str, Any] = self.find(list_id, task_id)
        for finished in [resource] + self.childrenOf(list_id, task_id):
            finished["status"] = "completed"
            finished["hidden"] = True
        resource["updated"] = self.tick()

    def uncheckOnPhone(self, list_id: str, task_id: str) -> None:
        resource: Dict[str, Any] = self.find(list_id, task_id)
        resource["status"] = "needsAction"
        resource.pop("hidden", None)
        resource["updated"] = self.tick()

    def deleteOnPhone(self, list_id: str, task_id: str) -> None:
        resource: Dict[str, Any] = self.find(list_id, task_id)
        for removed in [resource] + self.childrenOf(list_id, task_id):
            removed["deleted"] = True
        resource["updated"] = self.tick()

    def addSubtaskOnPhone(self, list_id: str, parent_id: str, title: str) -> str:
        resource: Dict[str, Any] = self.insert(list_id, {"title": title}, parent_id)
        self.writes.pop()
        return resource["id"]

    def unindentOnPhone(self, list_id: str, task_id: str) -> None:
        """Drag a subtask out of its task so it becomes an ordinary task."""
        resource: Dict[str, Any] = self.find(list_id, task_id)
        resource.pop("parent", None)
        resource["updated"] = self.tick()

    def subtasks(self, list_id: str, parent_id: str) -> List[Dict[str, Any]]:
        """Live subtasks of a task, in the order Google shows them."""
        return [dict(child) for child in self.childrenOf(list_id, parent_id) if not child.get("deleted")]

    def openTasks(self, list_id: str) -> List[Dict[str, Any]]:
        return [
            dict(resource)
            for resource in self.tasks_by_list[list_id].values()
            if resource.get("status") == "needsAction" and not resource.get("deleted")
        ]

    def allOpenTitles(self) -> List[str]:
        titles: List[str] = []
        for list_id in self.tasks_by_list:
            titles.extend(resource.get("title", "") for resource in self.openTasks(list_id))
        return sorted(titles)
