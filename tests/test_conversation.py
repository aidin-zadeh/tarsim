from pathlib import Path

from tarsim.contracts import Placement
from tarsim.service import TarsimService
from tarsim.workflow import PrototypeWorkflow
from tarsim.workflow.conversation import ProjectConversation, TurnRequest
from p01_designer import DeterministicP01Designer, create_p01
from tarsim.projects import IntakeFile, ProjectRequest


def test_chat_restores_project_history_and_reviews_exact_placement(tmp_path: Path) -> None:
    repository = Path(__file__).resolve().parents[1]

    def conversation() -> ProjectConversation:
        service = TarsimService(repository, tmp_path / "projects", designer=DeterministicP01Designer())
        return ProjectConversation(PrototypeWorkflow(service, tmp_path / "checkpoint.sqlite"))

    chat = conversation()
    project_id = create_p01(chat.service).project_id

    def send(text: str, **options):
        return chat.send(project_id, TurnRequest(text=text, **options))

    assert send("Make the P01 figure")["workflow"]["interrupt"]["kind"] == "confirm-intake"
    concept = send("Confirm brief")
    assert "without a concept" in concept["messages"][-1]["text"]
    draft = send("Design figure")
    web = draft["messages"][-1]["figure"]["variant"]["preview_png_path"]
    newsletter = Placement.NEWSLETTER_BODY
    first_newsletter = send("Show figure", placement=newsletter)["messages"][-1]["figure"]["variant"]["preview_png_path"]
    evidence = send("Show evidence", selected_id="checkpoint-to-task-context")
    assert "No linked evidence" not in evidence["messages"][-1]["text"]

    chat = conversation()
    assert chat.history(project_id) == evidence["messages"]
    assert chat.workflow.status(project_id)["interrupt"]["kind"] == "author-review"
    web_approval = send("Approve web", approve_preview=web)["project"].approvals[Placement.WEB_ARTICLE_INLINE]
    revised = send("Move Task context first in the newsletter")
    latest = revised["messages"][-1]["figure"]["variant"]["preview_png_path"]
    assert latest != first_newsletter
    assert revised["project"].approvals == {Placement.WEB_ARTICLE_INLINE: web_approval}
    assert revised["project"].variants[newsletter].scene.objects[2].element_id == "task-context"
    assert revised["project"].variants[Placement.WEB_ARTICLE_INLINE].scene.objects[2].element_id == "frozen-features"
    assert revised["project"].current_plan == draft["project"].current_plan
    historical = send("Compare", reference_preview=first_newsletter)
    assert "current render" in historical["messages"][-1]["text"]
    stale = send("Approve old preview", placement=newsletter, approve_preview=first_newsletter)
    assert "superseded" in stale["messages"][-1]["text"]
    assert newsletter not in stale["project"].approvals
    final = send("Approve newsletter", placement=newsletter, approve_preview=latest)
    assert final["workflow"]["phase"] == "exported"
    assert len(final["project"].exports) == 3


def test_multiple_chats_can_share_a_project_group_and_accept_files(tmp_path: Path) -> None:
    repository = Path(__file__).resolve().parents[1]
    service = TarsimService(repository, tmp_path / "chats")
    chat = ProjectConversation(PrototypeWorkflow(service, tmp_path / "checkpoint.sqlite"))
    group = service.store.create_group("Research figures")
    first = service.create_project(ProjectRequest(title="First", prompt="Illustrate the workflow."))
    second = service.create_project(ProjectRequest(title="Second", prompt="Show the results.", group_id=group.id))
    service.store.assign_group(first.project_id, group.id)
    result = chat.send(first.project_id, TurnRequest(text="Use the attached tables.", files=[
        IntakeFile(name="results.csv", kind="text", content="condition,score\nbaseline,4"),
        IntakeFile(name="notes.md", kind="text", content="# Notes\nThe score is a count."),
    ]))
    assert result["messages"][0]["file_names"] == ["results.csv", "notes.md"]
    assert len(result["project"].current_brief.source_ids) == 2
    assert service.load(second.project_id).intake.attachments == []
    assert {item.group_id for item in service.list_projects()} == {group.id}
    assert service.store.assign_group(first.project_id, None).group_id is None
