from django.conf import settings
from django.db import models
from django.urls import reverse


class Conversation(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="conversations")
    title = models.CharField(max_length=120)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("chat:conversation", args=[self.pk])

    def history(self):
        """Earlier (question, answer) pairs, used to make sense of follow-up questions."""
        pairs, question = [], None
        for message in self.messages.all():
            if message.role == Message.USER:
                question = message.content
            elif question and not message.is_error and not message.abstained:
                pairs.append((question, message.content))
                question = None
        return pairs


class Message(models.Model):
    USER, ASSISTANT = "user", "assistant"
    ROLES = [(USER, "User"), (ASSISTANT, "Assistant")]

    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    role = models.CharField(max_length=10, choices=ROLES)
    content = models.TextField()
    # Filled in for assistant messages only: what the RAG engine returned.
    sources = models.JSONField(default=list, blank=True)
    verification = models.JSONField(null=True, blank=True)
    abstained = models.BooleanField(default=False)
    is_error = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"{self.role}: {self.content[:60]}"

    @property
    def cited(self):
        """Numbers of the sources the answer actually cites."""
        return (self.verification or {}).get("cited_sources", [])

    @property
    def cited_sources(self):
        return [s for s in self.sources if s["n"] in self.cited]

    @property
    def other_sources(self):
        return [s for s in self.sources if s["n"] not in self.cited]

    @property
    def citation_check(self):
        """Summary of the citation check, for the badge under each answer."""
        sentences = (self.verification or {}).get("sentences", [])
        if not sentences:
            return None
        flagged = [s for s in sentences if s["status"] != "supported"]
        return {"total": len(sentences), "supported": len(sentences) - len(flagged), "flagged": flagged}
