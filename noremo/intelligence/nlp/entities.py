"""Named Entity Recognition using spaCy."""

from dataclasses import dataclass, field
from typing import Optional

from noremo.config import settings


@dataclass
class Entity:
    """A named entity extracted from text."""

    text: str
    label: str  # PERSON, ORG, GPE, LOC, etc.
    start: int
    end: int
    count: int = 1


@dataclass
class EntityExtractionResult:
    """Result of entity extraction."""

    persons: list[str] = field(default_factory=list)
    organizations: list[str] = field(default_factory=list)
    locations: list[str] = field(default_factory=list)
    dates: list[str] = field(default_factory=list)
    money: list[str] = field(default_factory=list)
    events: list[str] = field(default_factory=list)
    all_entities: list[Entity] = field(default_factory=list)

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON storage."""
        return {
            "persons": self.persons,
            "organizations": self.organizations,
            "locations": self.locations,
            "dates": self.dates,
            "money": self.money,
            "events": self.events,
        }


class EntityExtractor:
    """Extract named entities from text using spaCy."""

    # Entity label mappings
    PERSON_LABELS = {"PERSON", "PER"}
    ORG_LABELS = {"ORG", "ORGANIZATION"}
    LOCATION_LABELS = {"GPE", "LOC", "FAC", "LOCATION"}
    DATE_LABELS = {"DATE", "TIME"}
    MONEY_LABELS = {"MONEY", "CARDINAL", "PERCENT"}
    EVENT_LABELS = {"EVENT"}

    def __init__(self, model_name: Optional[str] = None):
        self.model_name = model_name or settings.spacy_model
        self._nlp = None

    def _load_model(self):
        """Lazy load the spaCy model."""
        if self._nlp is None:
            try:
                import spacy

                self._nlp = spacy.load(self.model_name)
            except OSError:
                # Model not installed, try to download
                import subprocess

                subprocess.run(
                    ["python", "-m", "spacy", "download", self.model_name],
                    check=True,
                )
                import spacy

                self._nlp = spacy.load(self.model_name)
        return self._nlp

    def extract(self, text: str, max_length: int = 100000) -> EntityExtractionResult:
        """Extract named entities from text.

        Args:
            text: The text to analyze
            max_length: Maximum text length (truncate if exceeded)

        Returns:
            EntityExtractionResult with categorized entities
        """
        nlp = self._load_model()

        # Truncate if too long
        if len(text) > max_length:
            text = text[:max_length]

        doc = nlp(text)

        result = EntityExtractionResult()
        seen = set()

        for ent in doc.ents:
            # Skip duplicates
            key = (ent.text.lower(), ent.label_)
            if key in seen:
                continue
            seen.add(key)

            entity = Entity(
                text=ent.text,
                label=ent.label_,
                start=ent.start_char,
                end=ent.end_char,
            )
            result.all_entities.append(entity)

            # Categorize by type
            if ent.label_ in self.PERSON_LABELS:
                result.persons.append(ent.text)
            elif ent.label_ in self.ORG_LABELS:
                result.organizations.append(ent.text)
            elif ent.label_ in self.LOCATION_LABELS:
                result.locations.append(ent.text)
            elif ent.label_ in self.DATE_LABELS:
                result.dates.append(ent.text)
            elif ent.label_ in self.MONEY_LABELS:
                result.money.append(ent.text)
            elif ent.label_ in self.EVENT_LABELS:
                result.events.append(ent.text)

        return result

    def extract_from_article(
        self,
        title: str,
        content: str,
    ) -> EntityExtractionResult:
        """Extract entities from article title and content.

        Combines results, with title entities weighted higher.
        """
        # Extract from content first
        result = self.extract(content)

        # Extract from title and merge (title entities are important)
        title_result = self.extract(title)

        # Add title entities to front of lists if not already present
        for person in reversed(title_result.persons):
            if person not in result.persons:
                result.persons.insert(0, person)

        for org in reversed(title_result.organizations):
            if org not in result.organizations:
                result.organizations.insert(0, org)

        for loc in reversed(title_result.locations):
            if loc not in result.locations:
                result.locations.insert(0, loc)

        return result
