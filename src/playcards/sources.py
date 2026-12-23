"""The allowlist of feeds. Reliability starts here: nothing else gets in."""

from playcards.models import Source, SourceKind

LAB, JOURNALISM, RESEARCH = SourceKind.LAB, SourceKind.JOURNALISM, SourceKind.RESEARCH

SOURCES = [
    Source(name="OpenAI", url="https://openai.com/news/rss.xml", kind=LAB),
    Source(name="Google DeepMind", url="https://deepmind.google/blog/rss.xml", kind=LAB),
    Source(name="Google AI", url="https://blog.google/technology/ai/rss/", kind=LAB),
    Source(name="Hugging Face", url="https://huggingface.co/blog/feed.xml", kind=LAB),
    Source(name="NVIDIA", url="https://blogs.nvidia.com/feed/", kind=LAB),
    Source(name="Microsoft Research", url="https://www.microsoft.com/en-us/research/feed/", kind=LAB),
    Source(
        name="MIT Technology Review",
        url="https://www.technologyreview.com/topic/artificial-intelligence/feed",
        kind=JOURNALISM,
    ),
    Source(
        name="The Verge",
        url="https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
        kind=JOURNALISM,
    ),
    Source(name="Ars Technica", url="https://arstechnica.com/ai/feed/", kind=JOURNALISM),
    Source(
        name="The Guardian",
        url="https://www.theguardian.com/technology/artificialintelligenceai/rss",
        kind=JOURNALISM,
    ),
    Source(
        name="IEEE Spectrum",
        url="https://spectrum.ieee.org/feeds/topic/artificial-intelligence.rss",
        kind=JOURNALISM,
    ),
    Source(name="BAIR", url="https://bair.berkeley.edu/blog/feed.xml", kind=RESEARCH),
    Source(name="arXiv cs.AI", url="https://rss.arxiv.org/rss/cs.AI", kind=RESEARCH),
]
