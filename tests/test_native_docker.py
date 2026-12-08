import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DOCKERFILE = ROOT / "garda_stand_native" / "Dockerfile"
DOCKERIGNORE = ROOT / ".dockerignore"
COMPOSE = ROOT / "garda_stand_native" / "docker-compose.yml"
ENV_EXAMPLE = ROOT / "garda_stand_native" / ".env.example"
GITIGNORE = ROOT / ".gitignore"
VIEWER_WORKFLOW = ROOT / ".github" / "workflows" / "docker-viewer.yml"
GENERATOR_WORKFLOW = ROOT / ".github" / "workflows" / "docker.yml"


class ViewerDockerfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dockerfile = DOCKERFILE.read_text(encoding="utf-8")
        cls.dockerignore = DOCKERIGNORE.read_text(encoding="utf-8")

    def test_image_uses_python_312_and_native_requirements(self):
        self.assertIn("FROM python:3.12-slim", self.dockerfile)
        self.assertIn("garda_stand_native/requirements.txt", self.dockerfile)
        self.assertIn("pip install -r", self.dockerfile)

    def test_image_copies_shared_dialects_and_only_native_demo(self):
        self.assertIn("COPY garda_stand ./garda_stand", self.dockerfile)
        self.assertIn("COPY garda_stand_native/demo", self.dockerfile)
        self.assertNotIn("COPY run.py", self.dockerfile)
        self.assertNotIn("COPY garda_stand_native/checker", self.dockerfile)
        self.assertNotIn("COPY . .", self.dockerfile)

    def test_container_is_non_root_and_exposes_health_checked_viewer_port(self):
        self.assertRegex(self.dockerfile, r"(?m)^USER (?!root(?:\s|$))\S+")
        self.assertRegex(self.dockerfile, r"(?m)^EXPOSE 8080$")
        self.assertIn("/healthz", self.dockerfile)

    def test_command_starts_only_native_viewer(self):
        self.assertIn("garda_stand_native/demo/server.py", self.dockerfile)
        self.assertIn("/app/garda_stand_native/demo/connections.json", self.dockerfile)
        self.assertIn("--host", self.dockerfile)
        self.assertNotIn("garda_stand_native/run.py", self.dockerfile)

    def test_build_context_excludes_runtime_secrets_but_keeps_example_config(self):
        self.assertIn("**/connections.json", self.dockerignore)
        self.assertIn("**/.env", self.dockerignore)
        self.assertNotIn("connections.example.json", self.dockerignore)


class ViewerComposeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.compose = COMPOSE.read_text(encoding="utf-8")
        cls.env_example = ENV_EXAMPLE.read_text(encoding="utf-8")
        cls.gitignore = GITIGNORE.read_text(encoding="utf-8")

    def test_compose_runs_independent_viewer_on_private_bind_by_default(self):
        self.assertIn("context: ..", self.compose)
        self.assertIn("garda_stand_native/Dockerfile", self.compose)
        self.assertIn("${VIEWER_BIND:-127.0.0.1}:${VIEWER_PORT:-8081}:8080", self.compose)
        self.assertIn("./demo/connections.json:/app/garda_stand_native/demo/connections.json:ro", self.compose)
        self.assertIn("env_file:", self.compose)
        self.assertNotIn("depends_on:", self.compose)
        self.assertNotIn("services:\n  stand:", self.compose)

    def test_env_example_has_blank_database_password_values_and_is_ignored(self):
        lines = dict(line.split("=", 1) for line in self.env_example.splitlines() if "=" in line)
        password_names = [name for name in lines if name.startswith("DB_PASSWORD_")]
        self.assertEqual(len(password_names), 8)
        self.assertTrue(all(lines[name] == "" for name in password_names))
        self.assertIn("VIEWER_BIND=127.0.0.1", self.env_example)
        self.assertIn("VIEWER_PORT=8081", self.env_example)
        self.assertIn("garda_stand_native/.env", self.gitignore)


class ViewerWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.viewer_workflow = VIEWER_WORKFLOW.read_text(encoding="utf-8")
        cls.generator_workflow = GENERATOR_WORKFLOW.read_text(encoding="utf-8")

    def test_viewer_publishes_separate_multiarch_ghcr_image(self):
        self.assertIn("ghcr.io/${{ github.repository }}-viewer", self.viewer_workflow)
        self.assertIn("platforms: linux/amd64,linux/arm64", self.viewer_workflow)
        self.assertIn("file: garda_stand_native/Dockerfile", self.viewer_workflow)
        self.assertIn("packages: write", self.viewer_workflow)
        self.assertIn('"claude/**"', self.viewer_workflow)
        self.assertIn('"v*"', self.viewer_workflow)

    def test_generator_publication_workflow_remains_unchanged(self):
        self.assertIn("images: ghcr.io/${{ github.repository }}", self.generator_workflow)
        self.assertNotIn("-viewer", self.generator_workflow)
        self.assertIn("context: .", self.generator_workflow)
        self.assertNotIn("garda_stand_native/Dockerfile", self.generator_workflow)


if __name__ == "__main__":
    unittest.main()
