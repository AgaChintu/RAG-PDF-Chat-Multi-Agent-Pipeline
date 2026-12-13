"""Editable built-in default slash commands (seeded cleanly on new user init & Guest mode)."""

from __future__ import annotations

from typing import Any

BUILTIN_DEFAULT_COMMANDS: list[dict[str, Any]] = [
    {
        "name": "/explain",
        "description": "Explain any technical or non-technical concept from basic to advanced level.",
        "instructions": (
            "Explain the requested topic from basic to advanced level. "
            "Use simple language, practical examples, clear headings, and a short summary.\n\n"
            "Topic / Question: {input}"
        ),
        "category": "General",
        "configuration": {
            "include_uploaded_docs": True,
            "use_conversation_history": True,
            "include_citations": True,
            "enable_web_search": False,
            "structured_output": True,
            "preferred_language": "English",
            "preferred_format": "Structured Headings & Summary",
            "required_variables": [],
            "optional_variables": ["input", "topic"],
        },
        "is_builtin": True,
        "action_type": "prompt",
    },
    {
        "name": "/summarize",
        "description": "Summarize uploaded documents or conversation content into key points and conclusions.",
        "instructions": (
            "Create a structured summary containing key points, important facts, definitions, and conclusions. "
            "Use only available source information.\n\n"
            "Focus area: {input}"
        ),
        "category": "Document Analysis",
        "configuration": {
            "include_uploaded_docs": True,
            "use_conversation_history": True,
            "include_citations": True,
            "enable_web_search": False,
            "structured_output": True,
            "preferred_language": None,
            "preferred_format": "Bullet Summary",
            "required_variables": [],
            "optional_variables": ["input", "document"],
        },
        "is_builtin": True,
        "action_type": "prompt",
    },
    {
        "name": "/compare",
        "description": "Compare two or more concepts, technologies, documents, or approaches in a table.",
        "instructions": (
            "Create a detailed comparison using a table. Explain similarities, differences, "
            "advantages, disadvantages, and suitable use cases.\n\n"
            "Items to compare: {input}"
        ),
        "category": "Research",
        "configuration": {
            "include_uploaded_docs": True,
            "use_conversation_history": True,
            "include_citations": True,
            "enable_web_search": False,
            "structured_output": True,
            "preferred_language": None,
            "preferred_format": "Markdown Comparison Table",
            "required_variables": [],
            "optional_variables": ["input", "technology1", "technology2"],
        },
        "is_builtin": True,
        "action_type": "prompt",
    },
    {
        "name": "/rag-test",
        "description": "Generate detailed RAG evaluation questions with expected answers and hallucination checks.",
        "instructions": (
            "Generate detailed RAG evaluation questions with expected answers. "
            "Include cross-document retrieval, analytical reasoning, numerical questions, "
            "source verification, and hallucination detection tests.\n\n"
            "Additional scope: {input}"
        ),
        "category": "RAG",
        "configuration": {
            "include_uploaded_docs": True,
            "use_conversation_history": False,
            "include_citations": True,
            "enable_web_search": False,
            "structured_output": True,
            "preferred_language": None,
            "preferred_format": "Numbered Test Suite",
            "required_variables": [],
            "optional_variables": ["input", "documents"],
        },
        "is_builtin": True,
        "action_type": "prompt",
    },
    {
        "name": "/research",
        "description": "Perform structured research separating verified source facts from assumptions.",
        "instructions": (
            "Analyze the requested topic thoroughly. Separate verified information from assumptions "
            "and provide sources wherever available.\n\n"
            "Research objective: {input}"
        ),
        "category": "Research",
        "configuration": {
            "include_uploaded_docs": True,
            "use_conversation_history": True,
            "include_citations": True,
            "enable_web_search": False,
            "structured_output": True,
            "preferred_language": None,
            "preferred_format": "Research Brief",
            "required_variables": [],
            "optional_variables": ["input", "topic"],
        },
        "is_builtin": True,
        "action_type": "prompt",
    },
    {
        "name": "/code-review",
        "description": "Review programming code for bugs, security issues, performance, and best practices.",
        "instructions": (
            "Analyze the provided code for bugs, performance issues, security problems, readability, "
            "and best practices. Explain problems and provide corrected code where appropriate.\n\n"
            "Code / Context:\n{input}"
        ),
        "category": "Programming",
        "configuration": {
            "include_uploaded_docs": False,
            "use_conversation_history": True,
            "include_citations": False,
            "enable_web_search": False,
            "structured_output": True,
            "preferred_language": None,
            "preferred_format": "Review Checklist + Corrected Code",
            "required_variables": ["input"],
            "optional_variables": [],
        },
        "is_builtin": True,
        "action_type": "prompt",
    },
    {
        "name": "/hinglish",
        "description": "Generate clear, practical explanations in natural Hindi-English (Hinglish).",
        "instructions": (
            "Respond in natural Hindi-English mixed language. Keep explanations simple, practical, "
            "and understandable for an engineering student.\n\n"
            "Question: {input}"
        ),
        "category": "Writing",
        "configuration": {
            "include_uploaded_docs": True,
            "use_conversation_history": True,
            "include_citations": True,
            "enable_web_search": False,
            "structured_output": False,
            "preferred_language": "Hinglish (Hindi + English)",
            "preferred_format": None,
            "required_variables": [],
            "optional_variables": ["input", "topic"],
        },
        "is_builtin": True,
        "action_type": "prompt",
    },
    {
        "name": "/export-chat",
        "description": "Open the Export Chat modal to export selected Q&A pairs as A4 PDF or editable DOCX.",
        "instructions": (
            "Allow the user to select conversation exchanges and export them as PDF or editable DOCX, "
            "including proper formatting and available generated images."
        ),
        "category": "General",
        "configuration": {
            "include_uploaded_docs": False,
            "use_conversation_history": False,
            "include_citations": True,
            "enable_web_search": False,
            "structured_output": False,
            "preferred_language": None,
            "preferred_format": "PDF / DOCX",
            "required_variables": [],
            "optional_variables": [],
        },
        "is_builtin": True,
        "action_type": "export_chat",
    },
]

