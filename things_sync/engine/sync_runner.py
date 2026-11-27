"""Runs one sync: read both sides, plan, check guards, apply, verify."""

from __future__ import annotations

import traceback
from typing import Any, Callable, Dict, List, Optional

from things_sync.config.sync_config import BUCKET_LABELS, SyncConfig
from things_sync.engine.mapping_samples import buildSamples
from things_sync.engine.plan_input import PlanInput
from things_sync.engine.run_lock import RunLock
from things_sync.engine.run_request import MODE_APPLY, MODE_DRY_RUN, RunRequest
from things_sync.engine.sync_action import KIND_LABELS, REVIEW, THINGS_WRITE_KINDS, SyncAction
from things_sync.engine.sync_executor import SyncExecutor
from things_sync.engine.sync_plan import SyncPlan
from things_sync.engine.sync_planner import SyncPlanner
from things_sync.sync_error import SyncError
from things_sync.utils import appFile, redactSecrets

MAX_PASSES: int = 3
SILENT_RUN: int = -1
ABORTING_CODES: List[str] = ["reauth_required", "cancelled", "things_unavailable"]


class SyncRunner:
    """Collaborators are injected so tests can run the whole flow against fakes."""

    def __init__(
        self,
        config_store: Any,
        store: Any,
        things_reader: Any,
        google_client: Any,
        things_writer: Optional[Any] = None,
        title_translator: Optional[Any] = None,
        notifier: Optional[Callable[[str, str], Any]] = None,
    ) -> None:
        self.config_store: Any = config_store
        self.store: Any = store
        self.things_reader: Any = things_reader
        self.google_client: Any = google_client
        self.things_writer: Optional[Any] = things_writer
        self.title_translator: Optional[Any] = title_translator
        self.notifier: Optional[Callable[[str, str], Any]] = notifier
        self.planner: SyncPlanner = SyncPlanner()

    # ---- entry point ----------------------------------------------------------

    def run(self, request: RunRequest) -> Dict[str, Any]:
        """Run under the cross-process lock and always leave a finished run record."""
        with RunLock(appFile("run.lock")):
            config: SyncConfig = self.config_store.load()
            mode: str = self.effectiveMode(request, config)
            run_id: int = self.store.startRun(mode, request.trigger, config.syncHash())
            summary: Dict[str, Any] = {}
            status: str = "failed"
            error_text: str = ""
            try:
                status = self.perform(run_id, request, config, mode, summary)
                error_text = summary.get("error", "")
            except SyncError as error:
                status = "cancelled" if error.code == "cancelled" else "failed"
                error_text = error.message
                summary["error_code"] = error.code
                self.log(run_id, "error", error.message)
            except Exception as error:
                error_text = "Unexpected error (" + type(error).__name__ + "): " + str(error)
                self.log(run_id, "error", error_text, {"trace": traceback.format_exc()[-3000:]})
            self.store.finishRun(run_id, status, summary, error_text, summary.get("fingerprint", ""))
            self.log(run_id, "info", "Run finished: " + status, {"status": status, "final": True})
            self.notifyIfNeeded(config, request, status, summary, error_text)
            finished: Optional[Dict[str, Any]] = self.store.getRun(run_id)
            return finished or {}

    def previewSettings(self, config: SyncConfig) -> Dict[str, Any]:
        """Plan with settings that are not saved yet. Reads both sides; writes nothing, logs nothing."""
        self.requireBindings(config)
        gathered: PlanInput = self.gather(SILENT_RUN, config)
        summary: Dict[str, Any] = {}
        self.fillSummary(summary, self.planner.plan(gathered))
        summary["samples"] = buildSamples(list(gathered.snapshot.tasks.values()), config)
        return summary

    def effectiveMode(self, request: RunRequest, config: SyncConfig) -> str:
        """Scheduled runs only apply settings the user has already applied by hand once."""
        if request.mode != MODE_APPLY or request.trigger != "schedule":
            return request.mode
        approved: Optional[str] = self.store.getMeta("approved_config_hash")
        return MODE_APPLY if approved == config.syncHash() else MODE_DRY_RUN

    # ---- the run itself -------------------------------------------------------

    def perform(self, run_id: int, request: RunRequest, config: SyncConfig, mode: str, summary: Dict[str, Any]) -> str:
        self.requireBindings(config)
        if mode != request.mode:
            self.log(run_id, "warning", "Settings changed since the last manual sync, so this scheduled run only previews.")
            summary["downgraded"] = True
        plan: SyncPlan = self.planOnce(run_id, config)
        action_ids: List[int] = self.store.recordActions(run_id, plan.actions)
        self.fillSummary(summary, plan)
        if mode == MODE_DRY_RUN:
            return "ok"
        blocked: List[Dict[str, str]] = [block for block in plan.blocks if block["code"] not in request.confirmed_blocks]
        if blocked:
            summary["error"] = " ".join(block["message"] for block in blocked)
            self.log(run_id, "warning", "Stopped before making changes: " + summary["error"])
            return "blocked"
        if request.expected_fingerprint and request.expected_fingerprint != plan.fingerprint():
            raise SyncError("plan_changed", "Things or Google changed since the preview. Review the new preview first.")
        return self.applyPlan(run_id, request, config, plan, action_ids, summary)

    def requireBindings(self, config: SyncConfig) -> None:
        if not config.boundListIds():
            raise SyncError("config_invalid", "No Things list is bound to a Google list yet. Choose lists in Settings.")

    def gather(self, run_id: int, config: SyncConfig) -> PlanInput:
        self.log(run_id, "info", "Reading Things")
        snapshot: Any = self.things_reader.read()
        for warning in snapshot.warnings:
            self.log(run_id, "warning", warning)
        google_tasks: Dict[str, List[Any]] = {}
        for list_id in config.boundListIds():
            self.log(run_id, "info", "Reading Google list for " + self.bucketsOf(config, list_id))
            google_tasks[list_id] = self.readGoogleList(config, list_id)
        return PlanInput(
            config=config,
            snapshot=snapshot,
            google_tasks=google_tasks,
            links=self.store.listLinks(),
            review_status=self.store.reviewFingerprints(),
            baselined_lists=self.store.baselinedLists(),
            previous_in_scope=self.store.getMeta("last_in_scope_count"),
        )

    def bucketsOf(self, config: SyncConfig, list_id: str) -> str:
        names: List[str] = [BUCKET_LABELS[bucket] for bucket, bound in config.list_bindings.items() if bound == list_id]
        return ", ".join(names)

    def readGoogleList(self, config: SyncConfig, list_id: str) -> List[Any]:
        try:
            return self.google_client.listTasks(list_id)
        except SyncError as error:
            if error.code != "not_found":
                raise
            raise SyncError(
                "config_invalid",
                "The Google list bound to " + self.bucketsOf(config, list_id) + " no longer exists. Pick another in Settings.",
            )

    def planOnce(self, run_id: int, config: SyncConfig) -> SyncPlan:
        plan: SyncPlan = self.planner.plan(self.gather(run_id, config))
        self.log(run_id, "info", "Planned " + str(len(plan.actions)) + " change(s)", {"by_kind": plan.countByKind()})
        return plan

    def fillSummary(self, summary: Dict[str, Any], plan: SyncPlan) -> None:
        summary.update(plan.stats)
        summary["warnings"] = plan.warnings
        summary["blocks"] = plan.blocks
        summary["fingerprint"] = plan.fingerprint()
        summary["planned"] = len(plan.actions)

    # ---- applying -------------------------------------------------------------

    def applyPlan(
        self,
        run_id: int,
        request: RunRequest,
        config: SyncConfig,
        plan: SyncPlan,
        action_ids: List[int],
        summary: Dict[str, Any],
    ) -> str:
        self.store.backup(config.backup_retention)
        executor: SyncExecutor = SyncExecutor(
            self.google_client, self.store, config, self.things_writer, self.title_translator
        )
        executor.run_id = run_id
        totals: Dict[str, int] = {"done": 0, "failed": 0}
        passes: int = 0
        remaining: Optional[SyncPlan] = plan
        while remaining is not None and passes < MAX_PASSES:
            passes += 1
            self.executeActions(run_id, request, executor, remaining.actions, action_ids, totals)
            self.store.markBaselined(config.boundListIds())
            wrote_things: bool = remaining.hasKind(THINGS_WRITE_KINDS)
            remaining = self.planOnce(run_id, config)
            settled: bool = not remaining.actions or not wrote_things or passes >= MAX_PASSES
            if settled or self.hasUnconfirmedBlocks(remaining, request):
                break
            action_ids = self.store.recordActions(run_id, remaining.actions, first_seq=totals["done"] + totals["failed"])
        return self.finishApply(run_id, request, config, remaining, totals, passes, summary)

    def hasUnconfirmedBlocks(self, plan: SyncPlan, request: RunRequest) -> bool:
        return any(block["code"] not in request.confirmed_blocks for block in plan.blocks)

    def executeActions(
        self,
        run_id: int,
        request: RunRequest,
        executor: SyncExecutor,
        actions: List[SyncAction],
        action_ids: List[int],
        totals: Dict[str, int],
    ) -> None:
        total: int = len(actions)
        for index, action in enumerate(actions):
            if request.isCancelled():
                raise SyncError("cancelled", "Cancelled. " + str(totals["done"]) + " change(s) were already applied.")
            self.executeOne(run_id, executor, action, action_ids[index], totals)
            self.log(run_id, "progress", "", {"done": index + 1, "total": total})

    def executeOne(
        self, run_id: int, executor: SyncExecutor, action: SyncAction, action_id: int, totals: Dict[str, int]
    ) -> None:
        label: str = KIND_LABELS.get(action.kind, action.kind) + ": " + action.title
        try:
            created: Dict[str, str] = executor.execute(action)
        except SyncError as error:
            totals["failed"] += 1
            self.store.updateAction(action_id, "failed", error.message)
            self.log(run_id, "error", label + " failed. " + error.message)
            if error.code in ABORTING_CODES:
                raise
            return
        totals["done"] += 1
        self.store.updateAction(action_id, "done", "", created.get("google_id", ""), created.get("things_uuid", ""))
        self.log(run_id, "info", label + (" (" + action.reason + ")" if action.reason else ""))

    def finishApply(
        self,
        run_id: int,
        request: RunRequest,
        config: SyncConfig,
        remaining: Optional[SyncPlan],
        totals: Dict[str, int],
        passes: int,
        summary: Dict[str, Any],
    ) -> str:
        left_over: int = len(remaining.actions) if remaining is not None else 0
        summary.update({"done": totals["done"], "failed": totals["failed"], "passes": passes})
        summary["remaining_actions"] = left_over
        summary["converged"] = left_over == 0
        summary["open_reviews"] = self.store.countOpenReviews()
        if remaining is not None:
            self.closeStaleReviews(remaining)
            summary["in_scope_after"] = remaining.stats.get("in_scope", 0)
            self.store.setMeta("last_in_scope_count", remaining.stats.get("in_scope", 0))
        if request.trigger != "schedule":
            self.store.setMeta("approved_config_hash", config.syncHash())
        if totals["failed"]:
            summary["error"] = str(totals["failed"]) + " change(s) failed; see the run's log."
            return "partial"
        if left_over:
            self.log(run_id, "warning", str(left_over) + " change(s) are still pending after this run.")
        return "ok"

    def closeStaleReviews(self, plan: SyncPlan) -> None:
        """Close review items whose situation no longer exists."""
        current: List[str] = list(plan.review_fingerprints)
        for item in self.store.listReviewItems("open", limit=100000):
            if item["fingerprint"] not in current:
                self.store.resolveReviewItem(item["id"], "no_longer_applies")

    # ---- logging and notifications --------------------------------------------

    def log(self, run_id: int, level: str, message: str, data: Optional[Dict[str, Any]] = None) -> None:
        if run_id != SILENT_RUN:
            self.store.addEvent(level, redactSecrets(message), run_id, data)

    def notifyIfNeeded(
        self, config: SyncConfig, request: RunRequest, status: str, summary: Dict[str, Any], error_text: str
    ) -> None:
        """Tell the user only when something needs them; quiet success stays quiet."""
        if self.notifier is None or not config.notify_on_attention or request.trigger != "schedule":
            return
        if status in ["failed", "blocked", "partial"]:
            self.notifier("Things sync needs attention", error_text or ("The run ended as " + status + "."))
        elif summary.get("downgraded"):
            self.notifier("Things sync paused", "Settings changed. Open the control center and run a sync to resume.")
        elif any(action_kind == REVIEW for action_kind in summary.get("by_kind", {})) and status == "ok":
            new_items: int = int(summary.get("by_kind", {}).get(REVIEW, 0))
            self.notifier("Things sync", str(new_items) + " new item(s) are waiting for your review.")
