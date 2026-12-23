"""The shape of a newsletter issue: the contract between the Writer, the checker and the renderer."""

from pydantic import BaseModel, Field


class KeyTerm(BaseModel):
    term: str
    meaning: str = Field(description="One plain sentence a beginner understands")


class Story(BaseModel):
    headline: str
    summary: str = Field(description="3 to 4 plain sentences: what happened")
    why_it_matters: str = Field(description="1 to 2 sentences for the reader's role")
    key_terms: list[KeyTerm] = Field(default_factory=list, max_length=3)
    article_ids: list[str] = Field(min_length=1)


class Diagram(BaseModel):
    """Described by the AI, drawn by our code. Steps are read left to right."""

    title: str
    steps: list[str] = Field(min_length=2, max_length=6, description="Each step 2 to 6 words")


class Lesson(BaseModel):
    title: str
    explanation: str = Field(description="Step by step, 150 to 250 words, no jargon left unexplained")
    analogy: str = Field(description="One everyday comparison that makes the idea click")
    diagram: Diagram
    try_it: str = Field(description="A small hands-on exercise, 30 minutes or less")
    article_ids: list[str] = Field(default_factory=list)


class QuickHit(BaseModel):
    text: str = Field(description="One sentence")
    article_id: str


class IssueContent(BaseModel):
    subject: str = Field(description="Email subject line, under 70 characters")
    intro: str = Field(description="2 sentences: what is in today's issue")
    stories: list[Story] = Field(min_length=1, max_length=5)
    lesson: Lesson
    quick_hits: list[QuickHit] = Field(default_factory=list, max_length=5)

    def article_ids(self) -> set[str]:
        ids = {i for s in self.stories for i in s.article_ids} | set(self.lesson.article_ids)
        return ids | {q.article_id for q in self.quick_hits}
