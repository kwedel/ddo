import copy
import sys
from typing import List, NamedTuple, Optional

import requests
import rich
from bs4 import BeautifulSoup
from rich.console import Console
from rich.panel import Panel


class WordDefinition(NamedTuple):
    """
    Represents a single definition of a word
    """

    level: str
    text: str
    style: Optional[str] = None
    example: Optional[str] = None
    indent: int = 0


class IdiomEntry(NamedTuple):
    """
    Represents an idiom and its definitions
    """

    word: str
    definitions: List[WordDefinition]


class WordEntry(NamedTuple):
    """
    Represents a complete dictionary entry for a word
    """

    word: str
    part_of_speech: str
    inflections: str
    etymology: Optional[str] = None
    phon: Optional[str] = None
    definitions: List[WordDefinition] = []
    synonyms: List[str] = []
    idioms: List[IdiomEntry] = []


BASE_URL = "https://ws.dsl.dk/ddo/query"


def parse_definitions(
    container,
    synonyms: List[str],
    indent: int,
    word_text: str,
    idioms: Optional[List[IdiomEntry]] = None,
) -> List[WordDefinition]:
    """
    Recursively parse definition spans, handling subdefinitions and collecting synonyms/related terms.
    """
    definitions = []
    # Find both definitions and idioms
    for span in container.find_all(["span"], class_=["def", "idiom"], recursive=False):
        # Handle idioms if we are collecting them
        if "idiom" in span.get("class", []) and idioms is not None:
            k_tag = span.find("span", class_="k")
            idiom_word = k_tag.get_text(strip=True) if k_tag else ""
            idiom_def_container = span.find("span", class_="def")
            idiom_definitions = []
            if idiom_def_container:
                # Recursively parse definitions for the idiom
                idiom_definitions = parse_definitions(
                    idiom_def_container, synonyms, 0, word_text
                )
            idioms.append(IdiomEntry(word=idiom_word, definitions=idiom_definitions))
            continue

        # Otherwise handle as a normal definition
        def_span = span
        level_tag = def_span.find("span", class_="l")
        level = level_tag.get_text(strip=True) if level_tag else ""

        dtrn_tag = def_span.find("span", class_="dtrn")
        style = None
        text = ""
        if dtrn_tag:
            style_tag = dtrn_tag.find("span", class_="style")
            if style_tag:
                style = style_tag.get_text(strip=True)
                # Create a copy to extract text without style
                dtrn_for_text = copy.copy(dtrn_tag)
                for s in dtrn_for_text.find_all("span", class_="style"):
                    s.decompose()
                text = dtrn_for_text.get_text(separator=" ", strip=True)
                text = " ".join(text.split())
            else:
                text = dtrn_tag.get_text(separator=" ", strip=True)

        example_tag = def_span.find("span", class_="ex")
        example = example_tag.get_text(strip=True) if example_tag else None

        # Collect synonyms/related from onyms within this definition
        onyms_tags = def_span.find_all(
            "span", class_=lambda x: x and "onyms" in x
        )
        for onyms in onyms_tags:
            for syn_k in onyms.find_all("span", class_="k"):
                syn_full = syn_k.get_text(separator=" ", strip=True)
                syn_text = " ".join(syn_full.split())
                if syn_text and syn_text.lower() != word_text.lower():
                    synonyms.append(syn_text)

        definition = WordDefinition(
            level=level,
            text=text,
            style=style,
            example=example,
            indent=indent,
        )
        definitions.append(definition)

        # Recurse for subdefinitions
        sub_definitions = parse_definitions(
            def_span, synonyms, indent + 1, word_text, idioms
        )
        definitions.extend(sub_definitions)

    return definitions


def lookup(word: str) -> List[WordEntry]:
    """
    Lookup a word in the Danish dictionary

    :param word: Word to lookup
    :return: List of WordEntry with word details (handles multiple matches)
    """
    params = {"q": word}

    try:
        response = requests.get(BASE_URL, params=params)
        response.raise_for_status()
    except requests.RequestException as e:
        rich.print(f"[bold red]Error fetching dictionary data:[/] {e}")
        sys.exit(1)

    soup = BeautifulSoup(response.text, "html.parser")

    entries = []
    for ar in soup.find_all("span", class_="ar"):
        head = ar.find("span", class_="head")
        k_span = head.find("span", class_="k") if head else None
        word_text = k_span.get_text(strip=True) if k_span else word

        pos_tag = ar.find("span", class_="pos")
        part_of_speech = pos_tag.get_text(strip=True) if pos_tag else "N/A"

        phon_tag = ar.find("span", class_="phon")
        phon = phon_tag.get_text(separator=" ", strip=True) if phon_tag else None

        inflections_tag = ar.find("span", class_="m")
        inflections = inflections_tag.get_text(strip=True) if inflections_tag else ""

        def_container = ar.find("span", class_="def")
        etymology = None
        definitions = []
        synonyms = []
        idioms = []

        if def_container:
            etym_tag = def_container.find("span", class_="etym")
            if etym_tag:
                etym_full = etym_tag.get_text(separator=" ", strip=True)
                etymology = " ".join(etym_full.split())  # Normalize spacing

            definitions = parse_definitions(
                def_container, synonyms, 0, word_text, idioms
            )

        # Deduplicate synonyms
        synonyms = list(set(synonyms))

        entry = WordEntry(
            word=word_text,
            part_of_speech=part_of_speech,
            inflections=inflections,
            etymology=etymology,
            phon=phon,
            definitions=definitions,
            synonyms=synonyms,
            idioms=idioms,
        )
        entries.append(entry)

    return entries


def display(entries: List[WordEntry]) -> None:
    """
    Display word data in a rich, formatted manner

    :param entries: List of WordEntry to display
    """
    if not entries:
        console = Console()
        console.print("[red]No results found.[/]")
        return

    console = Console()

    for i, entry in enumerate(entries):
        if i > 0:
            console.print("\n" + "─" * console.width + "\n")

        # Word header
        console.print(
            Panel(
                f"[bold cyan]{entry.word}[/] [italic]{entry.part_of_speech}[/italic]",
                title="Den Danske Ordbog",
                border_style="blue",
            )
        )

        # Inflections
        if entry.inflections:
            console.print(f"[bold]Bøjning:[/] {entry.inflections}")

        # Udtale (pronunciation)
        if entry.phon is not None:
            console.print(f"[bold]Udtale:[/] {rich.markup.escape(entry.phon)}")
        else:
            console.print("[bold]Udtale:[/] N/A")

        # Etymology
        if entry.etymology:
            console.print(f"[bold]Etymologi:[/] {rich.markup.escape(entry.etymology)}")

        # Definitions
        if entry.definitions:
            console.print("\n[bold underline]Betydninger:[/]")
            for definition in entry.definitions:
                level_part = (
                    f"[green]{definition.level}[/green] " if definition.level else ""
                )
                text_part = rich.markup.escape(definition.text)
                style_part = (
                    f" [italic]{rich.markup.escape('[' + definition.style + ']')}[/italic]"
                    if definition.style
                    else ""
                )
                full_def = f"{level_part}{text_part}{style_part}".strip()
                indent_str = "  " * definition.indent
                console.print(f"{indent_str}{full_def}")

                # Add example if exists
                if definition.example:
                    ex_indent = "  " * (definition.indent + 1)
                    console.print(
                        f"{ex_indent}[dim italic]Example: {rich.markup.escape(definition.example)}[/dim italic]"
                    )
        else:
            console.print("[italic]No definitions found.[/]")

        # Idioms
        if entry.idioms:
            console.print("\n[bold underline]Idiomer & Talemåder:[/]")
            for idiom in entry.idioms:
                console.print(f"[bold magenta]{idiom.word}[/]")
                for definition in idiom.definitions:
                    level_part = (
                        f"[green]{definition.level}[/green] " if definition.level else ""
                    )
                    text_part = rich.markup.escape(definition.text)
                    style_part = (
                        f" [italic]{rich.markup.escape('[' + definition.style + ']')}[/italic]"
                        if definition.style
                        else ""
                    )
                    full_def = f"{level_part}{text_part}{style_part}".strip()
                    indent_str = "  " * (definition.indent + 1)
                    console.print(f"{indent_str}{full_def}")

                    if definition.example:
                        ex_indent = "  " * (definition.indent + 2)
                        console.print(
                            f"{ex_indent}[dim italic]Example: {rich.markup.escape(definition.example)}[/dim italic]"
                        )

        # Synonyms
        if entry.synonyms:
            console.print(
                f"\n[bold]Synonymer & Relateret:[/] {', '.join(entry.synonyms)}"
            )

    console.print("\n")
