from rest_framework.test import APITestCase
from collab.models import User, Workspace, WorkspaceMember, Document, Comment


class CommentDetailTest(APITestCase):

    def test_detail_returns_200(self):
        user = User.objects.create_user(
            username="kt",
            email="kt@example.com",
            password="pass12345"
        )

        ws = Workspace.objects.create(name="W", owner=user)

        WorkspaceMember.objects.create(
            workspace=ws,
            user=user,
            role="admin"
        )

        doc = Document.objects.create(
            workspace=ws,
            title="D",
            created_by=user
        )

        comment = Comment.objects.create(
            document=doc,
            author=user,
            content="hi"
        )

        self.client.force_authenticate(user)

        response = self.client.get(f"/api/comments/{comment.pk}/")

        self.assertEqual(response.status_code, 200, response.content)