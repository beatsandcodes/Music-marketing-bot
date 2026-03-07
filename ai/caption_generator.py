# ai/caption_generator.py

from __future__ import annotations
from dataclasses import dataclass
import openai


@dataclass
class CaptionSet:
    instagram_caption: str
    youtube_title: str
    youtube_description: str
    hashtags: list[str]


async def generate_captions(transcript: str) -> CaptionSet:
    prompt = f"""
You are a social media music marketer.

Given these lyrics or transcript from a music clip:

{transcript}

Generate:
1. Instagram caption
2. YouTube Shorts title
3. YouTube description
4. 8 viral music hashtags

Return JSON.
"""

    response = await openai.ChatCompletion.acreate(
        model="gpt-4o-mini",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.7,
    )

    content = response.choices[0].message.content

    # parse JSON here (simplified)
    data = eval(content)

    return CaptionSet(**data)