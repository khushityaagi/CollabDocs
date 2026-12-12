from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APITestCase

from collab.models import AuditLog, Document, DocumentVersion, Workspace, WorkspaceMember

User = get_user_model()


class BaseCase(APITestCase):
    def setUp(self):
        self.alice = User.objects.create_user("alice", "alice@x.com", "StrongPass123!")
        self.bob = User.objects.create_user("bob", "bob@x.com", "StrongPass123!")
        self.carol = User.objects.create_user("carol", "carol@x.com", "StrongPass123!")
        self.client.force_authenticate(self.alice)

    def make_workspace(self, name="Team Space"):
        r = self.client.post("/api/workspaces/", {"name": name}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return r.data["id"]

    def make_doc(self, ws, title="First doc", content="hello"):
        r = self.client.post(
            "/api/documents/", {"workspace": ws, "title": title, "content": content}, format="json"
        )
        self.assertEqual(r.status_code, 201, r.data)
        return r.data["id"]


class UserTests(BaseCase):
    def test_register_and_validation(self):
        self.client.force_authenticate(None)
        r = self.client.post("/api/users/", {"username": "dan", "email": "dan@x.com",
                                             "password": "StrongPass123!"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertNotIn("password", r.data)
        dup = self.client.post("/api/users/", {"username": "dan2", "email": "DAN@x.com",
                                               "password": "StrongPass123!"}, format="json")
        self.assertEqual(dup.status_code, 400)
        self.assertEqual(dup.data["error"], "Validation failed.")

    def test_cannot_edit_other_user(self):
        r = self.client.patch(f"/api/users/{self.bob.id}/", {"first_name": "x"}, format="json")
        self.assertEqual(r.status_code, 403)


class WorkspaceTests(BaseCase):
    def test_create_adds_admin_member_and_audit(self):
        ws = self.make_workspace()
        m = WorkspaceMember.objects.get(workspace_id=ws, user=self.alice)
        self.assertEqual(m.role, WorkspaceMember.Role.ADMIN)
        self.assertTrue(AuditLog.objects.filter(model_name="Workspace", object_id=ws).exists())

    @override_settings(DEBUG=True)
    def test_rollback_on_failure(self):
        r = self.client.post("/api/workspaces/", {"name": "Doomed"}, format="json",
                             HTTP_X_SIMULATE_FAILURE="true")
        self.assertEqual(r.status_code, 500)
        self.assertFalse(Workspace.objects.filter(name="Doomed").exists())
        self.assertEqual(WorkspaceMember.objects.count(), 0)
        self.assertEqual(AuditLog.objects.count(), 0)

    def test_duplicate_member_returns_409(self):
        ws = self.make_workspace()
        body = {"user": str(self.bob.id), "role": "editor"}
        self.assertEqual(self.client.post(f"/api/workspaces/{ws}/members/", body, format="json").status_code, 201)
        r = self.client.post(f"/api/workspaces/{ws}/members/", body, format="json")
        self.assertEqual(r.status_code, 409)

    def test_unknown_user_returns_404(self):
        ws = self.make_workspace()
        r = self.client.post(f"/api/workspaces/{ws}/members/",
                             {"user": "11111111-1111-1111-1111-111111111111"}, format="json")
        self.assertEqual(r.status_code, 404)

    def test_only_admin_adds_members(self):
        ws = self.make_workspace()
        self.client.post(f"/api/workspaces/{ws}/members/", {"user": str(self.bob.id), "role": "editor"}, format="json")
        self.client.force_authenticate(self.bob)
        r = self.client.post(f"/api/workspaces/{ws}/members/", {"user": str(self.carol.id)}, format="json")
        self.assertEqual(r.status_code, 403)

    def test_outsider_gets_404(self):
        ws = self.make_workspace()
        self.client.force_authenticate(self.carol)
        self.assertEqual(self.client.get(f"/api/workspaces/{ws}/").status_code, 404)

    def test_duplicate_name_validation(self):
        self.make_workspace("Same")
        r = self.client.post("/api/workspaces/", {"name": "same"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_stats(self):
        ws = self.make_workspace()
        self.make_doc(ws)
        r = self.client.get(f"/api/workspaces/{ws}/stats/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["documents"]["total"], 1)
        self.assertEqual(r.data["documents"]["drafts"], 1)
        self.assertEqual(r.data["members_by_role"], {"admin": 1})


class DocumentTests(BaseCase):
    def test_create_makes_version_1_and_audit_created(self):
        ws = self.make_workspace()
        doc = self.make_doc(ws)
        self.assertEqual(list(DocumentVersion.objects.filter(document_id=doc).values_list("version_number", flat=True)), [1])
        log = AuditLog.objects.get(model_name="Document", object_id=doc)
        self.assertEqual(log.action, "created")
        self.assertEqual(log.actor, self.alice)

    def test_update_makes_version_2_and_audit_updated(self):
        ws = self.make_workspace()
        doc = self.make_doc(ws)
        r = self.client.put(f"/api/documents/{doc}/", {"title": "Renamed doc", "content": "v2", "status": "published"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["version_count"], 2)
        versions = self.client.get(f"/api/documents/{doc}/versions/").data
        self.assertEqual([v["version_number"] for v in versions], [2, 1])
        actions = list(AuditLog.objects.filter(model_name="Document", object_id=doc).order_by("created_at").values_list("action", flat=True))
        self.assertEqual(actions, ["created", "updated"])

    @override_settings(DEBUG=True)
    def test_rollback_leaves_no_trace(self):
        ws = self.make_workspace()
        doc = self.make_doc(ws)
        r = self.client.put(f"/api/documents/{doc}/", {"title": "Should fail", "content": "x"},
                            format="json", HTTP_X_SIMULATE_FAILURE="true")
        self.assertEqual(r.status_code, 500)
        self.assertEqual(Document.objects.get(pk=doc).title, "First doc")
        self.assertEqual(DocumentVersion.objects.filter(document_id=doc).count(), 1)
        self.assertEqual(AuditLog.objects.filter(object_id=doc).count(), 1)

    def test_viewer_cannot_write(self):
        ws = self.make_workspace()
        doc = self.make_doc(ws)
        self.client.post(f"/api/workspaces/{ws}/members/", {"user": str(self.bob.id), "role": "viewer"}, format="json")
        self.client.force_authenticate(self.bob)
        self.assertEqual(self.client.get(f"/api/documents/{doc}/").status_code, 200)
        self.assertEqual(self.client.put(f"/api/documents/{doc}/", {"title": "Hacked!", "content": ""}, format="json").status_code, 403)
        self.assertEqual(self.client.post("/api/documents/", {"workspace": ws, "title": "Nope nope"}, format="json").status_code, 403)

    def test_filters_q_status_tag_dates(self):
        ws = self.make_workspace()
        d1 = self.make_doc(ws, "Python guide", "django stuff")
        d2 = self.make_doc(ws, "Cooking notes", "pasta")
        self.client.post(f"/api/documents/{d2}/tags/", {"tags": ["Food", "python"]}, format="json")
        get = lambda qs: {d["id"] for d in self.client.get(f"/api/documents/?{qs}").data["results"]}
        self.assertEqual(get("q=django"), {d1})
        self.assertEqual(get("q=python"), {d1, d2})  # d2 matched via tag name
        self.assertEqual(get("tag=food"), {d2})
        self.assertEqual(get("status=draft,published"), {d1, d2})
        self.assertEqual(get("status=archived"), set())
        self.assertEqual(get("created_after=2020-01-01&created_before=2999-01-01"), {d1, d2})
        self.assertEqual(self.client.get("/api/documents/?created_after=garbage").status_code, 400)
        self.assertEqual(self.client.get("/api/documents/?workspace=not-a-uuid").status_code, 400)

    def test_summary(self):
        ws = self.make_workspace()
        doc = self.make_doc(ws)
        self.client.put(f"/api/documents/{doc}/", {"title": "Updated doc", "content": "b"}, format="json")
        self.client.post("/api/comments/", {"document": doc, "content": "nice"}, format="json")
        r = self.client.get(f"/api/documents/{doc}/summary/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.data["versions"], r.data["comments"], r.data["latest_version_number"]), (2, 1, 2))

    def test_tags_validation(self):
        ws = self.make_workspace()
        doc = self.make_doc(ws)
        self.assertEqual(self.client.post(f"/api/documents/{doc}/tags/", {"tags": []}, format="json").status_code, 400)
        r = self.client.post(f"/api/documents/{doc}/tags/", {"tags": ["A", "a", "b"]}, format="json")
        self.assertEqual(r.data["tags"], ["a", "b"])

    def test_missing_document_404(self):
        r = self.client.get("/api/documents/11111111-1111-1111-1111-111111111111/")
        self.assertEqual(r.status_code, 404)
        self.assertIn("error", r.data)

    def test_query_count_is_flat(self):
        ws = self.make_workspace()
        for i in range(5):
            d = self.make_doc(ws, f"Doc number {i}")
            self.client.post(f"/api/documents/{d}/tags/", {"tags": ["x", "y"]}, format="json")
        with self.assertNumQueries(3):  # count + page + tags prefetch; independent of row count
            self.client.get("/api/documents/")


class CommentTests(BaseCase):
    def test_threaded_comments(self):
        ws = self.make_workspace()
        doc = self.make_doc(ws)
        top = self.client.post("/api/comments/", {"document": doc, "content": "top"}, format="json").data
        reply = self.client.post("/api/comments/", {"document": doc, "content": "reply", "parent": top["id"]}, format="json")
        self.assertEqual(reply.status_code, 201)
        lst = self.client.get(f"/api/comments/?document={doc}&top_level=true").data["results"]
        self.assertEqual(len(lst), 1)
        self.assertEqual(lst[0]["reply_count"], 1)

    def test_parent_must_match_document(self):
        ws = self.make_workspace()
        d1, d2 = self.make_doc(ws, "Doc one"), self.make_doc(ws, "Doc two")
        top = self.client.post("/api/comments/", {"document": d1, "content": "top"}, format="json").data
        r = self.client.post("/api/comments/", {"document": d2, "content": "x", "parent": top["id"]}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_viewer_can_comment_outsider_cannot(self):
        ws = self.make_workspace()
        doc = self.make_doc(ws)
        self.client.post(f"/api/workspaces/{ws}/members/", {"user": str(self.bob.id), "role": "viewer"}, format="json")
        self.client.force_authenticate(self.bob)
        self.assertEqual(self.client.post("/api/comments/", {"document": doc, "content": "hi"}, format="json").status_code, 201)
        self.client.force_authenticate(self.carol)
        self.assertEqual(self.client.post("/api/comments/", {"document": doc, "content": "hi"}, format="json").status_code, 403)


class AuditLogTests(BaseCase):
    def test_list_and_filter(self):
        ws = self.make_workspace()
        doc = self.make_doc(ws)
        r = self.client.get(f"/api/audit-logs/?model_name=document&object_id={doc}&action=created,updated")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["count"], 1)
        self.client.force_authenticate(self.carol)
        self.assertEqual(self.client.get("/api/audit-logs/").data["count"], 0)
