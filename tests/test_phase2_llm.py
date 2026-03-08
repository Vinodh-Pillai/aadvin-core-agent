import unittest
from types import SimpleNamespace

from aadvin_core_agent.llm.factory import get_provider_client
from aadvin_core_agent.model_orchestrator import ModelOrchestrator


class LLMFactoryTests(unittest.TestCase):
    def test_factory_supports_known_providers(self):
        for provider in ["ollama", "openai_compatible", "vllm", "lm_studio"]:
            client = get_provider_client(provider)
            self.assertTrue(hasattr(client, "generate_response"))

    def test_factory_rejects_unknown_provider(self):
        with self.assertRaises(ValueError):
            get_provider_client("unknown")


class ModelOrchestratorTests(unittest.IsolatedAsyncioTestCase):
    async def test_route_request_uses_provider_client(self):
        orchestrator = ModelOrchestrator()

        class FakeProvider:
            async def generate_response(self, messages, config):
                return {"content": "ok", "raw": {"messages": messages, "model": config.model_name}}

        # monkeypatch module function import path used by orchestrator
        import aadvin_core_agent.model_orchestrator as orchestrator_module

        original = orchestrator_module.get_provider_client
        orchestrator_module.get_provider_client = lambda _provider: FakeProvider()
        try:
            config = SimpleNamespace(
                provider_type="ollama",
                endpoint_url="http://localhost:11434",
                model_name="llama3.1",
                api_key=None,
                timeout=10,
                retry_count=0,
            )
            response = await orchestrator.route_request(
                messages=[{"role": "user", "content": "hello"}],
                config=config,
                task_type="analysis",
            )
        finally:
            orchestrator_module.get_provider_client = original

        self.assertEqual(response["content"], "ok")
        self.assertIn("llama3.1", orchestrator.monitor_memory_usage()["active_models"])
