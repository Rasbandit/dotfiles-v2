"""use-bun.py: npm and its like are blocked where Bun does the same."""
import pytest

from conftest import git_run

SCRIPT = "executable_use-bun.py"


@pytest.fixture
def run(hook):
    return lambda command, cwd: hook(SCRIPT, tool_name="Bash", tool_input={"command": command}, cwd=str(cwd))


@pytest.mark.parametrize(("command", "instead"), [
    ("npm ci", "bun install"),
    ("npm install left-pad", "bun add"),
    ("npm run -s build 2>&1 | tail -3", "bun run"),
    ("cd web && npm test", "bun run test"),
    ("CI=1 timeout 60 npx astro build", "bunx"),
    ("bash -c 'npx serve'", "bunx"),
    ("npm --prefix web run build", "bun run"),
    ("pnpm dlx serve", "bunx"),
    ("yarn", "bun install"),
    ("yarn build", "bun run build"),
    ("pnpm -w add left-pad", "bun add"),
    ("npm -w web run build", "bun run"),
])
def test_blocks_and_names_the_bun_command(run, clone, command, instead):
    folder = clone()
    (folder / "web").mkdir()
    done = run(command, folder)
    assert done.returncode == 2
    assert f"Use `{instead}` here" in done.stderr


@pytest.mark.parametrize("command", [
    "bun install", "bunx serve", "node --test a.mjs", "npm publish", "npm view astro version", "npm install -g varlock", "npm --version",
    "git commit -m 'drop npm ci'", "grep -rn 'npm run' .", "echo 'unclosed",
])
def test_lets_the_rest_through(run, clone, command):
    assert run(command, clone()).returncode == 0


def test_blocks_outside_a_repo(run, tmp_path):
    assert run("npx serve", tmp_path).returncode == 2


def test_a_repo_not_converted_yet_keeps_its_tool(run, clone):
    folder = clone()
    (folder / "src").mkdir()
    (folder / "package-lock.json").write_text("{}")
    assert run("npm test", folder / "src").returncode == 0
    assert run("yarn", folder).returncode == 2


def test_the_repo_of_the_folder_counts_not_the_one_around_the_command(run, clone):
    old, new = clone("old"), clone("new")
    (old / "package-lock.json").write_text("{}")
    assert run(f"cd {old} && npm ci", new).returncode == 0
    assert run(f"npm --prefix {new} ci", old).returncode == 2


def test_somebody_elses_repo_is_left_alone(run, clone):
    assert run("npm ci", clone(owner="withastro")).returncode == 0


def test_odd_input_is_let_through(run, clone, hook):
    assert hook(SCRIPT, tool_input=["x"]).returncode == 0


@pytest.mark.parametrize("command", [
    "command -v npx", "command -v yarn && yarn --version", "command -v pnpm", "pnpm publish", "yarn publish", "pnpm view astro version",
    "pnpm config get registry", "pnpm store prune", "pnpm add -g serve", "yarn global add serve", "npm install --location=global serve",
    "git clone https://github.com/withastro/astro a && cd a && npm ci", 'cd "$NOT_SET" && npm ci',
])
def test_more_that_goes_through(run, clone, command):
    assert run(command, clone()).returncode == 0


def test_a_g_for_the_script_is_not_a_global_install(run, clone):
    assert run('npm test -- -g "one name"', clone()).returncode == 2


def test_a_repo_elsewhere_than_github_is_somebody_elses(run, clone):
    folder = clone()
    git_run(folder, "remote", "set-url", "origin", "https://gitlab.com/them/theirs.git")
    assert run("npm ci", folder).returncode == 0


def test_a_machine_without_bun_keeps_npm(hook, clone, tmp_path):
    env = {"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"}
    done = hook(SCRIPT, env=env, tool_name="Bash", tool_input={"command": "npm ci"}, cwd=str(clone()))
    assert done.returncode == 0
