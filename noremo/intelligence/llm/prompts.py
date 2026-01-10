"""Prompt templates for LLM analysis."""

SYSTEM_PROMPT = """You are an expert media analyst specializing in news suppression and censorship detection.
Your task is to analyze news articles and assess whether they show signs of being suppressed or under-covered.

You should:
1. Evaluate the newsworthiness and public interest value of the story
2. Assess whether the coverage level matches the story's importance
3. Identify potential reasons why a story might be suppressed
4. Look for patterns consistent with coordinated suppression

Be objective and evidence-based. Avoid speculation without clear indicators."""


SUPPRESSION_ANALYSIS_PROMPT = """Analyze this news article for potential suppression indicators.

ARTICLE TITLE: {title}

ARTICLE CONTENT:
{content}

SOURCE: {source_name} ({source_url})

CURRENT METRICS:
- Sources covering this story: {source_count}
- Suppression likelihood score: {suppression_score}/10
- Legitimacy rating: {legitimacy_score}/10
- Detected indicators: {indicators}

ANALYSIS TASK:
1. **Story Assessment**: Briefly describe what this story is about and its potential significance.

2. **Newsworthiness Evaluation**: Rate the public interest value (1-10) and explain why.

3. **Coverage Analysis**: Given the story's importance, is the current coverage level appropriate, low, or high?

4. **Suppression Indicators**: Identify any signs suggesting this story may be suppressed:
   - Are powerful interests affected?
   - Is the timing suspicious (weekend release, holiday)?
   - Are there patterns of similar stories being ignored?
   - Is this being covered internationally but not domestically?

5. **Alternative Explanations**: What legitimate reasons might explain low coverage?

6. **Confidence Assessment**: How confident are you that suppression may be occurring? (0-100%)

Please provide your analysis in a structured format."""


ENTITY_EXTRACTION_PROMPT = """Extract key entities from this news article.

ARTICLE:
{content}

Extract and categorize:
1. PEOPLE: Named individuals mentioned (full names preferred)
2. ORGANIZATIONS: Companies, government agencies, NGOs, etc.
3. LOCATIONS: Countries, cities, regions mentioned
4. KEY TOPICS: Main subjects/themes of the article

Format your response as JSON:
{{
    "people": ["Name 1", "Name 2"],
    "organizations": ["Org 1", "Org 2"],
    "locations": ["Location 1", "Location 2"],
    "topics": ["Topic 1", "Topic 2"]
}}"""


SUMMARY_PROMPT = """Summarize this news article in 2-3 sentences, focusing on:
1. What happened
2. Who is involved
3. Why it matters

ARTICLE:
{content}

Provide a concise, objective summary."""


CORRELATION_PROMPT = """Compare these two articles and determine if they cover the same story.

ARTICLE 1:
Title: {title1}
Content: {content1}

ARTICLE 2:
Title: {title2}
Content: {content2}

Questions:
1. Do these articles cover the same news story or event? (yes/no)
2. If yes, what is the shared story?
3. Similarity score (0-100): How similar are they in coverage?
4. Key differences in framing or emphasis?

Respond in JSON format:
{{
    "same_story": true/false,
    "shared_topic": "description if same story",
    "similarity_score": 0-100,
    "differences": ["diff1", "diff2"]
}}"""
