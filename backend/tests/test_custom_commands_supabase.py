"""Automated tests for Supabase Custom Slash Commands, Auth, Security, Import/Export & RAG execution.

Note: Runs deterministically against mocked Supabase Auth / PostgREST HTTP transport and
mocked LLM calls when live SUPABASE_URL / SUPABASE_ANON_KEY are not set in `.env`.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from langchain_community.vectorstores import FAISS
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.messages import AIMessage, AIMessageChunk

from app.commands import (
    BUILTIN_DEFAULT_COMMANDS,
    CommandConfiguration,
    CommandPreviewRequest,
    assemble_command_execution,
    extract_placeholders,
    normalize_and_validate_command_name,
    parse_slash_input,
    preview_command,
    validate_supabase_config,
)
from app.config import Settings
from app.commands.supabase_client import SupabaseCommandRepository
from app.intelligent_rag.document_profile import clear_document_profile_cache
from app.intelligent_rag.orchestrator import IntelligentRAGOrchestrator
from app.intelligent_rag.query_planner import clear_query_plan_cache
from app.main import app
from app.routes.chat import set_llm_service
from app.routes.upload import set_services as set_upload_services
from app.services.llm_service import LLMService
from app.services.pdf_processor import PDFProcessor
from app.services.session_vector_registry import SessionVectorRegistry
from app.services.vector_store import VectorStoreService


class _CmdTestEmbeddings(Embeddings):
    _TERMS = ["rag", "retrieval", "vector", "faiss", "python", "architecture"]

    def _vec(self, text: str) -> list[float]:
        low = (text or "").lower()
        return [float(low.count(t)) + 0.1 for t in self._TERMS]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)


class _FakeHttpxResponse:
    def __init__(self, status_code: int, payload: Any) -> None:
        self.status_code = status_code
        self._payload = payload
        self.text = json.dumps(payload) if not isinstance(payload, str) else payload

    def json(self) -> Any:
        if isinstance(self._payload, str):
            return json.loads(self._payload)
        return self._payload


class _FakeSupabaseNetwork:
    """In-memory GoTrue + PostgREST emulator with strict owner RLS enforcement."""

    def __init__(self) -> None:
        self.users: dict[str, dict[str, Any]] = {}
        self.tokens: dict[str, dict[str, str]] = {}
        self.rows: list[dict[str, Any]] = []
        self.captured_headers: list[dict[str, str]] = []

    def add_user(self, uid: str, email: str, token: str, refresh: str) -> None:
        self.users[email] = {"id": uid, "email": email}
        self.tokens[token] = {"id": uid, "email": email, "refresh": refresh}

    def _user_from_headers(self, headers: dict[str, str]) -> dict[str, str] | None:
        auth = headers.get("Authorization") or headers.get("authorization") or ""
        if auth.lower().startswith("bearer "):
            tok = auth[7:].strip()
            return self.tokens.get(tok)
        return None

    def make_client_cls(self):
        net = self

        class _Client:
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                pass

            def __enter__(self) -> "_Client":
                return self

            def __exit__(self, *args: Any) -> None:
                pass

            def get(self, url: str, headers: dict[str, str] | None = None, params: dict[str, str] | None = None) -> _FakeHttpxResponse:
                hdrs = headers or {}
                net.captured_headers.append(dict(hdrs))
                if url.endswith("/auth/v1/user"):
                    u = net._user_from_headers(hdrs)
                    if not u:
                        return _FakeHttpxResponse(401, {"msg": "Invalid JWT"})
                    return _FakeHttpxResponse(200, {"id": u["id"], "email": u["email"]})

                if "/rest/v1/custom_commands" in url:
                    u = net._user_from_headers(hdrs)
                    if not u:
                        return _FakeHttpxResponse(401, {"message": "JWT required"})
                    # Simulate PostgreSQL RLS `auth.uid() = user_id`
                    filtered = [dict(r) for r in net.rows if r["user_id"] == u["id"]]
                    p = params or {}
                    if "id" in p and p["id"].startswith("eq."):
                        cid = p["id"][3:]
                        filtered = [r for r in filtered if r["id"] == cid]
                    if "name" in p and p["name"].startswith("eq."):
                        cname = p["name"][3:]
                        filtered = [r for r in filtered if r["name"] == cname]
                    return _FakeHttpxResponse(200, filtered)
                return _FakeHttpxResponse(404, {"message": "Unknown URL"})

            def post(self, url: str, headers: dict[str, str] | None = None, json: Any = None) -> _FakeHttpxResponse:
                hdrs = headers or {}
                net.captured_headers.append(dict(hdrs))
                if url.endswith("/auth/v1/signup"):
                    email = json["email"]
                    uid = str(uuid.uuid4())
                    tok = f"jwt-{uid}"
                    ref = f"ref-{uid}"
                    net.add_user(uid, email, tok, ref)
                    return _FakeHttpxResponse(
                        200,
                        {
                            "user": {"id": uid, "email": email},
                            "access_token": tok,
                            "refresh_token": ref,
                            "expires_in": 3600,
                        },
                    )
                if "grant_type=password" in url:
                    email = json["email"]
                    for tok, u in net.tokens.items():
                        if u["email"] == email:
                            return _FakeHttpxResponse(
                                200,
                                {
                                    "user": {"id": u["id"], "email": u["email"]},
                                    "access_token": tok,
                                    "refresh_token": u["refresh"],
                                    "expires_in": 3600,
                                },
                            )
                    return _FakeHttpxResponse(400, {"error_description": "Invalid login credentials"})
                if "grant_type=refresh_token" in url:
                    rt = json["refresh_token"]
                    for tok, u in net.tokens.items():
                        if u["refresh"] == rt:
                            return _FakeHttpxResponse(
                                200,
                                {
                                    "user": {"id": u["id"], "email": u["email"]},
                                    "access_token": tok,
                                    "refresh_token": rt,
                                    "expires_in": 3600,
                                },
                            )
                    return _FakeHttpxResponse(401, {"error_description": "Invalid refresh token"})
                if url.endswith("/auth/v1/logout"):
                    return _FakeHttpxResponse(204, {})
                if "/rest/v1/custom_commands" in url:
                    u = net._user_from_headers(hdrs)
                    if not u:
                        return _FakeHttpxResponse(401, {"message": "JWT required"})
                    items = json if isinstance(json, list) else [json]
                    inserted = []
                    now = datetime.now(timezone.utc).isoformat()
                    ignore_dup = "ignore-duplicates" in (hdrs.get("Prefer") or "")
                    for item in items:
                        # RLS CHECK (auth.uid() = user_id)
                        if item["user_id"] != u["id"]:
                            return _FakeHttpxResponse(403, {"message": "RLS violation"})
                        dup = any(r["user_id"] == u["id"] and r["name"] == item["name"] for r in net.rows)
                        if dup:
                            if ignore_dup:
                                continue
                            return _FakeHttpxResponse(
                                409,
                                {"code": "23505", "message": "duplicate key value violates unique constraint"},
                            )
                        row = {
                            "id": str(uuid.uuid4()),
                            "user_id": u["id"],
                            "name": item["name"],
                            "description": item["description"],
                            "instructions": item["instructions"],
                            "category": item.get("category", "Custom"),
                            "configuration": item.get("configuration", {}),
                            "is_builtin": bool(item.get("is_builtin", False)),
                            "action_type": item.get("action_type", "prompt"),
                            "is_favorite": bool(item.get("is_favorite", False)),
                            "usage_count": int(item.get("usage_count", 0)),
                            "last_used_at": item.get("last_used_at"),
                            "created_at": now,
                            "updated_at": now,
                        }
                        net.rows.append(row)
                        inserted.append(dict(row))
                    return _FakeHttpxResponse(201, inserted)
                return _FakeHttpxResponse(404, {"message": "Unknown URL"})

            def patch(self, url: str, headers: dict[str, str] | None = None, params: dict[str, str] | None = None, json: Any = None) -> _FakeHttpxResponse:
                hdrs = headers or {}
                net.captured_headers.append(dict(hdrs))
                u = net._user_from_headers(hdrs)
                if not u:
                    return _FakeHttpxResponse(401, {"message": "JWT required"})
                p = params or {}
                cid = p.get("id", "").replace("eq.", "")
                now = datetime.now(timezone.utc).isoformat()
                updated = []
                for r in net.rows:
                    if r["id"] == cid and r["user_id"] == u["id"]:
                        new_name = json.get("name", r["name"])
                        if new_name != r["name"] and any(
                            o["user_id"] == u["id"] and o["name"] == new_name and o["id"] != cid
                            for o in net.rows
                        ):
                            return _FakeHttpxResponse(409, {"code": "23505", "message": "duplicate key"})
                        for k, v in json.items():
                            r[k] = v
                        r["updated_at"] = now
                        updated.append(dict(r))
                return _FakeHttpxResponse(200, updated)

            def delete(self, url: str, headers: dict[str, str] | None = None, params: dict[str, str] | None = None) -> _FakeHttpxResponse:
                hdrs = headers or {}
                u = net._user_from_headers(hdrs)
                if not u:
                    return _FakeHttpxResponse(401, {"message": "JWT required"})
                p = params or {}
                cid = p.get("id", "").replace("eq.", "")
                kept = []
                deleted = []
                for r in net.rows:
                    if r["id"] == cid and r["user_id"] == u["id"]:
                        deleted.append(dict(r))
                    else:
                        kept.append(r)
                net.rows = kept
                return _FakeHttpxResponse(200, deleted)

        return _Client


class TestMigrationAndDefaults(unittest.TestCase):
    def test_sql_migration_defines_rls_and_constraints(self) -> None:
        mig_path = (
            Path(__file__).resolve().parents[2]
            / "supabase"
            / "migrations"
            / "001_create_custom_commands.sql"
        )
        self.assertTrue(mig_path.exists())
        sql = mig_path.read_text(encoding="utf-8")
        for expected in [
            "CREATE TABLE IF NOT EXISTS public.custom_commands",
            "id UUID PRIMARY KEY",
            "user_id UUID NOT NULL REFERENCES auth.users(id)",
            "configuration JSONB NOT NULL",
            "uq_custom_commands_user_name",
            "ENABLE ROW LEVEL SECURITY",
            "auth.uid() = user_id",
            "'Education'",
            "set_custom_commands_updated_at",
        ]:
            self.assertIn(expected, sql)

    def test_builtin_defaults_present(self) -> None:
        names = {item["name"] for item in BUILTIN_DEFAULT_COMMANDS}
        self.assertEqual(
            names,
            {
                "/explain",
                "/summarize",
                "/compare",
                "/rag-test",
                "/research",
                "/code-review",
                "/hinglish",
                "/export-chat",
            },
        )


class TestCommandParserAndAssembly(unittest.TestCase):
    def test_parse_slash_input_ignores_urls_paths_and_math(self) -> None:
        self.assertIsNone(parse_slash_input("https://example.com/explain"))
        self.assertIsNone(parse_slash_input("folder/file/explain"))
        self.assertIsNone(parse_slash_input("What is 1/2 + 3/4?"))
        self.assertIsNone(parse_slash_input("// inline comment"))
        self.assertEqual(parse_slash_input("/EXPLAIN What is RAG?"), ("/explain", "What is RAG?"))

    def test_validate_command_name_rules(self) -> None:
        self.assertEqual(normalize_and_validate_command_name("/study-notes"), "/study-notes")
        self.assertEqual(normalize_and_validate_command_name("/UPPER"), "/upper")
        for bad in ["explain", "/bad space", "/bad_under", "/new", "/manage"]:
            with self.assertRaises(ValueError):
                normalize_and_validate_command_name(bad)

    def test_placeholder_extraction_and_required_variable_resolution(self) -> None:
        cfg = CommandConfiguration(required_variables=["topic"])
        assembled = assemble_command_execution(
            command_name="/teach",
            instructions="Teach {topic} simply with ```\n{ignored_in_code}\n```",
            configuration=cfg,
            raw_input="",
        )
        self.assertEqual(assembled.detected_variables, ["topic"])
        self.assertEqual(assembled.missing_required_variables, ["topic"])

        resolved = assemble_command_execution(
            command_name="/teach",
            instructions="Teach {topic} cleanly",
            configuration=cfg,
            raw_input="Vector Databases",
        )
        self.assertEqual(resolved.missing_required_variables, [])
        self.assertIn("Teach Vector Databases cleanly", resolved.custom_instructions)
        self.assertIn("<custom_command_instructions>", resolved.custom_instructions)

    def test_preview_command_builds_summary(self) -> None:
        req = CommandPreviewRequest(
            name="/quiz",
            description="Quiz generator",
            instructions="Create a quiz on {subject}",
            category="Education",
            configuration=CommandConfiguration(preferred_language="Hinglish"),
            sample_input="Neural Networks",
            variable_values={"subject": "Neural Networks"},
        )
        res = preview_command(req)
        self.assertEqual(res.command_name, "/quiz")
        self.assertEqual(res.missing_required_variables, [])
        self.assertIn("Language: Hinglish", res.configuration_summary)
        self.assertIn("Create a quiz on Neural Networks", res.assembled_prompt)


class TestSupabaseAuthAndPostgrestMocked(unittest.TestCase):
    def test_unconfigured_supabase_gracefully_reports_unavailable(self) -> None:
        ok, reason = validate_supabase_config(
            Settings(supabase_url="", supabase_anon_key="")
        )
        self.assertFalse(ok)
        self.assertIsNotNone(reason)

        with patch("app.routes.auth.validate_supabase_config", return_value=(False, "Missing keys")):
            client = TestClient(app)
            resp = client.get("/auth/status")
            self.assertEqual(resp.status_code, 200)
            body = resp.json()
            self.assertFalse(body["configured"])
            self.assertFalse(body["authenticated"])

    def test_crud_rls_isolation_duplicate_import_export_without_service_key_leak(self) -> None:
        net = _FakeSupabaseNetwork()
        net.add_user("user-a", "alice@example.com", "tok-a", "ref-a")
        net.add_user("user-b", "bob@example.com", "tok-b", "ref-b")

        fake_settings = Settings(
            supabase_url="https://demo.supabase.co",
            supabase_anon_key="anon-public-key",
            supabase_service_role_key="SECRET-SERVICE-KEY-DO-NOT-LEAK",
        )
        client = TestClient(app)

        with (
            patch("app.commands.supabase_client.get_settings", return_value=fake_settings),
            patch("app.commands.supabase_client.httpx.Client", net.make_client_cls()),
            patch("app.routes.auth.validate_supabase_config", return_value=(True, None)),
        ):
            # Sign in Alice
            login_resp = client.post(
                "/auth/login",
                json={"email": "alice@example.com", "password": "password123"},
            )
            self.assertEqual(login_resp.status_code, 200)
            tok_a = login_resp.json()["access_token"]

            # Seed defaults via first GET /commands?seed_if_empty=true
            list_resp = client.get(
                "/commands?seed_if_empty=true",
                headers={"Authorization": f"Bearer {tok_a}"},
            )
            self.assertEqual(list_resp.status_code, 200)
            self.assertEqual(len(list_resp.json()["commands"]), len(BUILTIN_DEFAULT_COMMANDS))

            # Create custom command for Alice
            create_resp = client.post(
                "/commands",
                headers={"Authorization": f"Bearer {tok_a}"},
                json={
                    "name": "/hinglish-notes",
                    "description": "Hinglish exam notes",
                    "instructions": "Explain {topic} in simple Hinglish",
                    "category": "Education",
                    "configuration": {"include_uploaded_docs": True, "required_variables": ["topic"]},
                    "is_favorite": True,
                },
            )
            self.assertEqual(create_resp.status_code, 200)
            cmd_id = create_resp.json()["id"]

            # Duplicate name for Alice returns 409 conflict
            dup_name = client.post(
                "/commands",
                headers={"Authorization": f"Bearer {tok_a}"},
                json={
                    "name": "/hinglish-notes",
                    "description": "Duplicate",
                    "instructions": "Duplicate text here",
                    "category": "Education",
                },
            )
            self.assertEqual(dup_name.status_code, 409)

            # Bob cannot update or delete Alice's command (RLS returns empty -> 404)
            bob_del = client.delete(
                f"/commands/{cmd_id}",
                headers={"Authorization": "Bearer tok-b"},
            )
            self.assertEqual(bob_del.status_code, 404)

            # Duplicate & Favorite toggle for Alice
            dup_resp = client.post(
                f"/commands/{cmd_id}/duplicate",
                headers={"Authorization": f"Bearer {tok_a}"},
                json={},
            )
            self.assertEqual(dup_resp.status_code, 200)
            self.assertEqual(dup_resp.json()["name"], "/hinglish-notes-copy")

            fav_resp = client.post(
                f"/commands/{cmd_id}/favorite",
                headers={"Authorization": f"Bearer {tok_a}"},
            )
            self.assertEqual(fav_resp.status_code, 200)
            self.assertFalse(fav_resp.json()["is_favorite"])

            # Export JSON bundle
            exp_resp = client.get("/commands/export", headers={"Authorization": f"Bearer {tok_a}"})
            self.assertEqual(exp_resp.status_code, 200)
            bundle = exp_resp.json()
            self.assertGreaterEqual(len(bundle["commands"]), 10)

            # Import conflict inspection -> rename
            inspect_resp = client.post(
                "/commands/import",
                headers={"Authorization": f"Bearer {tok_a}"},
                json={
                    "duplicate_strategy": "inspect",
                    "commands": [
                        {
                            "name": "/hinglish-notes",
                            "description": "Updated desc",
                            "instructions": "Updated prompt",
                            "category": "Education",
                        }
                    ],
                },
            )
            self.assertEqual(inspect_resp.status_code, 200)
            self.assertTrue(inspect_resp.json()["requires_confirmation"])
            self.assertEqual(inspect_resp.json()["conflict_names"], ["/hinglish-notes"])

            rename_resp = client.post(
                "/commands/import",
                headers={"Authorization": f"Bearer {tok_a}"},
                json={
                    "duplicate_strategy": "rename",
                    "commands": [
                        {
                            "name": "/hinglish-notes",
                            "description": "Imported desc",
                            "instructions": "Imported prompt",
                            "category": "Education",
                        }
                    ],
                },
            )
            self.assertEqual(rename_resp.status_code, 200)
            self.assertEqual(rename_resp.json()["renamed_count"], 1)

            # Assert service_role_key was NEVER sent in HTTP headers or leaked in JSON
            for h in net.captured_headers:
                for val in h.values():
                    self.assertNotIn("SECRET-SERVICE-KEY-DO-NOT-LEAK", str(val))


class TestRagCommandExecutionIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp(prefix="cmd_rag_test_")
        self.emb = _CmdTestEmbeddings()
        self.registry = SessionVectorRegistry(5)
        self.llm_service = LLMService(
            Settings(openrouter_api_key="or-test", groq_api_key="g-test", default_llm_provider="openrouter")
        )
        set_llm_service(self.llm_service)
        set_upload_services(PDFProcessor(), self.registry)
        clear_document_profile_cache()
        clear_query_plan_cache()

    def tearDown(self) -> None:
        shutil.rmtree(self.temp_dir, ignore_errors=True)
        clear_document_profile_cache()
        clear_query_plan_cache()

    def _seed_session_doc(self, session_id: str) -> None:
        docs = [
            Document(
                page_content="FAISS is used for fast dense similarity search in RAG pipelines.",
                metadata={"source": "rag_notes.pdf", "page": 1, "display_page": 1, "document_type": "pdf"},
            )
        ]
        vec = VectorStoreService(session_id=session_id)
        vec.embeddings = self.emb
        vec.vectorstore = FAISS.from_documents(docs, self.emb)
        self.registry._stores[session_id] = vec

    def test_existing_and_intelligent_and_stream_and_compare_commands(self) -> None:
        sid = str(uuid.uuid4())
        self._seed_session_doc(sid)
        client = TestClient(app)
        seen_prompts: list[str] = []

        class _FakeLLM:
            def invoke(self, prompt_or_msgs: Any) -> AIMessage:
                if isinstance(prompt_or_msgs, list):
                    joined = "\n".join(str(getattr(m, "content", "")) for m in prompt_or_msgs)
                else:
                    joined = str(prompt_or_msgs)
                seen_prompts.append(joined)
                if "search_queries" in joined or "query_planner" in joined or "Query Planner" in joined:
                    return AIMessage(
                        content=json.dumps(
                            {
                                "intent": "explain topic",
                                "complexity": "simple",
                                "target_dimensions": ["Overview"],
                                "search_queries": [
                                    {
                                        "query": "FAISS RAG",
                                        "dimension": "Overview",
                                        "rationale": "Retrieve FAISS architecture overview",
                                    }
                                ],
                                "answer_requirements": ["Overview summary"],
                            }
                        )
                    )
                if "detected_sections" in joined or "document_type" in joined:
                    return AIMessage(
                        content=json.dumps(
                            {
                                "document_type": "technical_note",
                                "title": "RAG Notes",
                                "main_subject": "FAISS RAG",
                                "detected_sections": ["Overview"],
                                "key_entities": ["FAISS"],
                                "technical_terms": ["vector search"],
                                "domain_terms": ["RAG"],
                                "main_topics": ["Retrieval"],
                                "important_dates_numbers": [],
                            }
                        )
                    )
                return AIMessage(content="Command-guided RAG answer about FAISS.")

        async def _fake_stream(
            *args: Any,
            **kwargs: Any,
        ) -> AsyncIterator[dict[str, Any]]:
            seen_prompts.append(str(kwargs.get("custom_instructions") or ""))
            yield {"type": "token", "content": "Streamed "}
            yield {"type": "token", "content": "command answer."}
            yield {
                "type": "complete",
                "model_used": "openrouter/free",
                "provider": "openrouter",
                "requested_provider": "openrouter",
                "fallback_used": False,
                "fallback_reason": None,
                "finish_reason": "stop",
                "chunk_count": 2,
                "char_count": 24,
            }

        cmd_payload = {
            "id": "guest-explain",
            "name": "/explain",
            "description": "Explain simply",
            "instructions": "Always explain using analogy for topic: {input}.",
            "category": "General",
            "configuration": {
                "include_uploaded_docs": True,
                "use_conversation_history": True,
                "include_citations": True,
                "enable_web_search": False,
                "structured_output": True,
            },
        }

        with (
            patch("app.services.llm_service.provider_has_credentials", return_value=True),
            patch.object(self.llm_service, "_build_llm", return_value=_FakeLLM()),
            patch.object(self.llm_service, "_build_custom_llm", return_value=_FakeLLM()),
            patch.object(self.llm_service, "stream_answer_with_failover", side_effect=_fake_stream),
        ):
            # 1) Pipeline 1 JSON (/ask)
            r1 = client.post(
                "/ask",
                headers={"X-Chat-Session-Id": sid},
                json={
                    "question": "FAISS",
                    "pipeline": "existing",
                    "provider": "openrouter",
                    "command_payload": cmd_payload,
                },
            )
            self.assertEqual(r1.status_code, 200, r1.text)
            self.assertEqual(r1.json()["command_used"], "/explain")
            self.assertTrue(any("Always explain using analogy for topic: FAISS." in p for p in seen_prompts))

            # 2) Pipeline 2 Intelligent RAG (/ask)
            r2 = client.post(
                "/ask",
                headers={"X-Chat-Session-Id": sid},
                json={
                    "question": "FAISS",
                    "pipeline": "intelligent",
                    "provider": "openrouter",
                    "command_payload": cmd_payload,
                },
            )
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(r2.json()["command_used"], "/explain")

            # 3) SSE Stream (/ask/stream)
            r3 = client.post(
                "/ask/stream",
                headers={"X-Chat-Session-Id": sid},
                json={
                    "question": "FAISS",
                    "pipeline": "existing",
                    "provider": "openrouter",
                    "command_payload": cmd_payload,
                },
            )
            self.assertEqual(r3.status_code, 200)
            self.assertIn('"/explain"', r3.text)

            # 4) Comparison Mode (/compare)
            r4 = client.post(
                "/compare",
                headers={"X-Chat-Session-Id": sid},
                json={
                    "question": "FAISS",
                    "provider": "openrouter",
                    "command_payload": cmd_payload,
                },
            )
            self.assertEqual(r4.status_code, 200)
            self.assertTrue(r4.json()["existing"]["success"])
            self.assertTrue(r4.json()["intelligent"]["success"])

            # 5) Pure-prompt command without any uploaded PDF in a brand-new session
            empty_sid = str(uuid.uuid4())
            pure_payload = {
                **cmd_payload,
                "name": "/code-review",
                "configuration": {"include_uploaded_docs": False},
            }
            r5 = client.post(
                "/ask",
                headers={"X-Chat-Session-Id": empty_sid},
                json={
                    "question": "print('hello')",
                    "pipeline": "existing",
                    "provider": "openrouter",
                    "command_payload": pure_payload,
                },
            )
            self.assertEqual(r5.status_code, 200)
            self.assertEqual(r5.json()["command_used"], "/code-review")

            # 6) Missing required variable -> 422
            req_payload = {
                **cmd_payload,
                "name": "/teach",
                "instructions": "Teach {topic}",
                "configuration": {"include_uploaded_docs": False, "required_variables": ["topic"]},
            }
            r6 = client.post(
                "/ask",
                headers={"X-Chat-Session-Id": empty_sid},
                json={
                    "question": "",
                    "command_payload": req_payload,
                },
            )
            self.assertEqual(r6.status_code, 422)
