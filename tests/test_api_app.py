import unittest

from aadvin_core_agent.api.app import _build_curl, _expected_contract


class ApiAppTests(unittest.TestCase):
    def test_expected_contract_schema_is_explicit(self):
        contract = _expected_contract()
        self.assertIn('state_classification', contract)
        self.assertIn('goal_status', contract)
        self.assertIn('command_safety', contract)

    def test_build_curl_formats_provider_payloads(self):
        messages = [
            {'role': 'system', 'content': 'json only'},
            {'role': 'user', 'content': 'plan'},
        ]
        ollama = _build_curl('ollama', 'http://localhost:11434', 'llama3', messages, None)
        openai = _build_curl('openai-compatible', 'http://localhost:8000', 'gpt', messages, 'secret')

        self.assertIn('/api/chat', ollama)
        self.assertIn('/v1/chat/completions', openai)
        self.assertIn('Authorization: Bearer secret', openai)


if __name__ == '__main__':
    unittest.main()
