# Everything you tune lives here: sources, topics, people, organizations.

# All 21 feed URLs below were live-verified against HTTP 200 RSS/Atom XML.
SOURCES = [
    {"name": "arXiv cs.CL",        "category": "research",    "url": "https://rss.arxiv.org/rss/cs.CL"},
    {"name": "arXiv cs.LG",        "category": "research",    "url": "https://rss.arxiv.org/rss/cs.LG"},
    {"name": "arXiv cs.AI",        "category": "research",    "url": "https://rss.arxiv.org/rss/cs.AI"},
    {"name": "arXiv cs.CV",        "category": "research",    "url": "https://rss.arxiv.org/rss/cs.CV"},
    {"name": "arXiv cs.RO",        "category": "research",    "url": "https://rss.arxiv.org/rss/cs.RO"},
    {"name": "arXiv stat.ML",      "category": "research",    "url": "https://rss.arxiv.org/rss/stat.ML"},
    {"name": "BAIR Blog",          "category": "research",    "url": "https://bair.berkeley.edu/blog/feed.xml"},
    {"name": "MIT News AI",        "category": "research",    "url": "https://news.mit.edu/topic/mitartificial-intelligence2-rss.xml"},
    {"name": "Hugging Face",       "category": "company",     "url": "https://huggingface.co/blog/feed.xml"},
    {"name": "OpenAI",             "category": "company",     "url": "https://openai.com/news/rss.xml"},
    {"name": "Google DeepMind",    "category": "company",     "url": "https://deepmind.google/blog/rss.xml"},
    {"name": "Google AI Blog",     "category": "company",     "url": "https://blog.google/technology/ai/rss/"},
    {"name": "NVIDIA Developer",   "category": "engineering", "url": "https://developer.nvidia.com/blog/feed"},
    {"name": "Lilian Weng",        "category": "engineering", "url": "https://lilianweng.github.io/index.xml"},
    {"name": "Simon Willison",     "category": "engineering", "url": "https://simonwillison.net/atom/everything/"},
    {"name": "MIT Tech Review AI", "category": "news",        "url": "https://www.technologyreview.com/topic/artificial-intelligence/feed"},
    {"name": "The Decoder",        "category": "news",        "url": "https://the-decoder.com/feed/"},
    {"name": "TechCrunch AI",      "category": "news",        "url": "https://techcrunch.com/category/artificial-intelligence/feed/"},
    {"name": "Ars Technica AI",    "category": "news",        "url": "https://arstechnica.com/ai/feed/"},
    {"name": "The Verge AI",       "category": "news",        "url": "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml"},
    {"name": "Wired AI",           "category": "news",        "url": "https://www.wired.com/feed/tag/ai/latest/rss"},
]

# Controlled taxonomy. A trailing * means prefix match. Title hits count triple.
TOPICS = {
    "Hallucination & evaluation": ["hallucinat*", "factuality", "benchmark*", "evaluat*", "faithfulness", "grounding"],
    "Retrieval & RAG": ["rag", "retrieval", "embedding*", "vector", "rerank*", "knowledge graph*"],
    "Agents": ["agent*", "mcp", "tool use", "tool-calling", "function calling", "computer use"],
    "LLMs": ["llm*", "language model*", "gpt", "claude", "gemini", "llama", "mistral", "transformer*", "fine-tun*"],
    "Safety & policy": ["safety", "alignment", "regulat*", "policy", "jailbreak*", "interpretab*", "red team*", "copyright"],
    "Vision & multimodal": ["vision", "image*", "video*", "multimodal", "diffusion", "segmentation"],
    "Robotics": ["robot*", "embodied", "manipulation"],
    "Infrastructure": ["gpu*", "cuda", "inference", "data center*", "quantiz*", "datacenter*", "chip*"],
}

# Curated influential AI researchers, founders, and educators.
PEOPLE = [
    {"slug": "sam-altman", "name": "Sam Altman", "known_for": "CEO of OpenAI; former president of Y Combinator; leading figure in commercial frontier AI deployment."},
    {"slug": "dario-amodei", "name": "Dario Amodei", "known_for": "Co-founder and CEO of Anthropic; former VP of Research at OpenAI; researcher in AI safety and scaling laws."},
    {"slug": "jensen-huang", "name": "Jensen Huang", "known_for": "Co-founder and CEO of NVIDIA; drove GPU-accelerated computing and CUDA infrastructure for deep learning."},
    {"slug": "demis-hassabis", "name": "Demis Hassabis", "known_for": "Co-founder and CEO of Google DeepMind; led AlphaGo and AlphaFold; 2024 Nobel Prize in Chemistry (shared)."},
    {"slug": "andrej-karpathy", "name": "Andrej Karpathy", "known_for": "Deep learning researcher and educator; former Tesla AI director and OpenAI founding member; author of Zero to Hero."},
    {"slug": "yann-lecun", "name": "Yann LeCun", "known_for": "Pioneer of convolutional neural networks and self-supervised learning; 2018 Turing Award winner."},
    {"slug": "geoffrey-hinton", "name": "Geoffrey Hinton", "known_for": "Deep learning pioneer, 2018 Turing Award, and 2024 Nobel Prize in Physics (shared with John Hopfield)."},
    {"slug": "yoshua-bengio", "name": "Yoshua Bengio", "known_for": "Deep learning pioneer and 2018 Turing Award winner; founder and scientific director of Mila."},
    {"slug": "fei-fei-li", "name": "Fei-Fei Li", "known_for": "Creator of ImageNet; Stanford professor and co-founder of World Labs working on spatial intelligence."},
    {"slug": "ilya-sutskever", "name": "Ilya Sutskever", "known_for": "Co-author of AlexNet and sequence-to-sequence learning; OpenAI co-founder; founder of Safe Superintelligence Inc."},
    {"slug": "andrew-ng", "name": "Andrew Ng", "known_for": "Co-founder of Google Brain and Coursera; founder of DeepLearning.AI; AI educator and investor."},
    {"slug": "chris-olah", "name": "Chris Olah", "known_for": "Mechanistic interpretability researcher; Anthropic co-founder; former Distill editor."},
    {"slug": "jeff-dean", "name": "Jeff Dean", "known_for": "Chief Scientist at Google; co-creator of MapReduce, Bigtable, TensorFlow, and Google Brain."},
    {"slug": "noam-shazeer", "name": "Noam Shazeer", "known_for": "Co-author of the Attention Is All You Need Transformer paper; co-founder of Character.AI; Google DeepMind researcher."},
    {"slug": "mira-murati", "name": "Mira Murati", "known_for": "Former CTO of OpenAI overseeing ChatGPT, DALL-E, and Codex productization; founder of Thinking Machines Lab."},
    {"slug": "mustafa-suleyman", "name": "Mustafa Suleyman", "known_for": "DeepMind co-founder; Inflection AI co-founder; CEO of Microsoft AI."},
    {"slug": "arthur-mensch", "name": "Arthur Mensch", "known_for": "Co-founder and CEO of Mistral AI; former Google DeepMind researcher specializing in sparse and open-weight LLMs."},
    {"slug": "aidan-gomez", "name": "Aidan Gomez", "known_for": "Co-author of the Transformer paper; co-founder and CEO of Cohere focused on enterprise language models."},
    {"slug": "percy-liang", "name": "Percy Liang", "known_for": "Stanford professor and director of the Center for Research on Foundation Models (CRFM); HELM benchmark lead."},
    {"slug": "kaiming-he", "name": "Kaiming He", "known_for": "MIT professor; creator of ResNet, Mask R-CNN, and Masked Autoencoders in computer vision."},
    {"slug": "lilian-weng", "name": "Lilian Weng", "known_for": "AI safety and reinforcement learning researcher; author of widely cited technical deep-dives on LLM agents and diffusion."},
    {"slug": "simon-willison", "name": "Simon Willison", "known_for": "Open-source developer, co-creator of Django and Datasette, and chronicler of practical LLM engineering."},
]

# Organizations matched by name in collected titles and summaries.
ORGS = [
    {"slug": "openai", "name": "OpenAI", "org_type": "lab", "match": ["OpenAI"]},
    {"slug": "anthropic", "name": "Anthropic", "org_type": "lab", "match": ["Anthropic"]},
    {"slug": "google-deepmind", "name": "Google DeepMind", "org_type": "lab", "match": ["Google DeepMind", "DeepMind"]},
    {"slug": "google-ai", "name": "Google AI", "org_type": "cloud & lab", "match": ["Google AI", "Google Search", "Gemini"]},
    {"slug": "nvidia", "name": "NVIDIA", "org_type": "semiconductor", "match": ["NVIDIA", "Nvidia"]},
    {"slug": "meta-ai", "name": "Meta AI", "org_type": "lab", "match": ["Meta AI", "Meta Platforms", "Llama"]},
    {"slug": "microsoft", "name": "Microsoft", "org_type": "cloud", "match": ["Microsoft"]},
    {"slug": "amazon-aws", "name": "Amazon / AWS", "org_type": "cloud", "match": ["Amazon", "AWS"]},
    {"slug": "apple-ml", "name": "Apple", "org_type": "hardware & ai", "match": ["Apple"]},
    {"slug": "mistral-ai", "name": "Mistral AI", "org_type": "lab", "match": ["Mistral AI", "Mistral"]},
    {"slug": "hugging-face", "name": "Hugging Face", "org_type": "open-source", "match": ["Hugging Face"]},
    {"slug": "cohere", "name": "Cohere", "org_type": "lab", "match": ["Cohere"]},
    {"slug": "xai", "name": "xAI", "org_type": "lab", "match": ["xAI", "Grok"]},
    {"slug": "stability-ai", "name": "Stability AI", "org_type": "multimodal", "match": ["Stability AI", "Stable Diffusion"]},
    {"slug": "perplexity", "name": "Perplexity", "org_type": "ai search", "match": ["Perplexity"]},
    {"slug": "scale-ai", "name": "Scale AI", "org_type": "data & eval", "match": ["Scale AI"]},
    {"slug": "groq", "name": "Groq", "org_type": "inference chips", "match": ["Groq"]},
    {"slug": "runway", "name": "Runway", "org_type": "video & media", "match": ["Runway"]},
    {"slug": "bair", "name": "Berkeley AI Research (BAIR)", "org_type": "university lab", "match": ["BAIR", "UC Berkeley"]},
    {"slug": "mit-csail", "name": "MIT", "org_type": "university lab", "match": ["MIT"]},
]
