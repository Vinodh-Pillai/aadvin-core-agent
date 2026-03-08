"""Phase 13: human-in-the-loop governance triggers."""

from dataclasses import dataclass


@dataclass(slots=True)
class HumanReviewDecision:
    required: bool
    reason: str | None = None


def should_require_human_review(*, steps: int, retries: int, backtracks: int, max_steps: int, max_retries: int, max_backtracks: int, unsafe_command: bool = False, repeated_loop: bool = False) -> HumanReviewDecision:
    if unsafe_command:
        return HumanReviewDecision(True, "unsafe_command_detected")
    if repeated_loop:
        return HumanReviewDecision(True, "repeated_command_loop")
    if steps > max_steps:
        return HumanReviewDecision(True, "max_steps_per_goal_exceeded")
    if retries > max_retries:
        return HumanReviewDecision(True, "max_retries_per_task_exceeded")
    if backtracks > max_backtracks:
        return HumanReviewDecision(True, "max_backtracks_per_task_exceeded")
    return HumanReviewDecision(False)
