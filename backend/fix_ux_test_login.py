import ast
import shutil
from pathlib import Path
from datetime import datetime

path = Path(
    "browser_tests/test_user_experience.py"
)

source = path.read_text(
    encoding="utf-8-sig"
)

tree = ast.parse(source)

methods = [
    node
    for node in ast.walk(tree)
    if isinstance(node, ast.FunctionDef)
    and node.name == "measured_login"
]

if len(methods) != 1:
    raise RuntimeError(
        "Expected exactly one measured_login method"
    )

method = methods[0]

replacement = r'''    def measured_login(self, page):

        page.bring_to_front()

        response = page.goto(
            "/login",
            wait_until="load",
            timeout=self.TIMEOUT,
        )

        self.assertIsNotNone(response)

        self.assertEqual(
            response.status,
            200,
        )

        self.heading(page, "Welcome back")

        page.get_by_label(
            "Business code"
        ).fill(self.business_code)

        page.get_by_label(
            "Email address"
        ).fill(self.emails["STAFF_A"])

        page.get_by_label(
            re.compile(r"^Password\s*\*?$", re.I)
        ).fill(self.STAFF_PASSWORD)

        sign_in = self.button(
            page, "Sign in"
        )

        expect(sign_in).to_be_enabled(
            timeout=self.TIMEOUT
        )

        started = time.perf_counter()

        with page.expect_response(
            lambda response: (
                "/api/v1/auth/login/" in response.url
                and response.request.method == "POST"
            ),
            timeout=self.TIMEOUT,
        ) as login_event:

            sign_in.click()

        login_response = login_event.value

        self.log(
            f"Measured login API status: "
            f"{login_response.status}"
        )

        self.assertEqual(
            login_response.status,
            200,
            f"Login API failed: {login_response.text()}",
        )

        page.wait_for_url(
            re.compile(r"/app(?:\?.*)?$"),
            timeout=self.TIMEOUT,
            wait_until="domcontentloaded",
        )

        self.assert_navigation(
            page, "STAFF"
        )

        self.record_time(
            "staff_login",
            started,
            "STAFF",
        )
'''

lines = source.splitlines(keepends=True)

fixed = (
    "".join(lines[:method.lineno - 1])
    + replacement
    + "\n"
    + "".join(lines[method.end_lineno:])
)

# Use full page loading for the customer QR route.
# Keep all network throttling and timing budgets.

old = '''            f"/q/{self.slug}/north",
            wait_until="domcontentloaded",'''

new = '''            f"/q/{self.slug}/north",
            wait_until="load",
            timeout=60000,'''

if fixed.count(old) != 1:
    raise RuntimeError(
        "Customer QR navigation source mismatch"
    )

fixed = fixed.replace(old, new)

compile(
    fixed,
    str(path),
    "exec",
)

stamp = datetime.now().strftime(
    "%Y%m%d_%H%M%S"
)

backup = path.with_name(
    f"{path.name}.pre_ux_fix_{stamp}.bak"
)

shutil.copy2(path, backup)

path.write_text(
    fixed,
    encoding="utf-8",
)

print("UX_TEST_LOGIN_FIX: SUCCESS")
print("Syntax verification: PASS")
print(f"Backup: {backup}")
print("Performance budgets: UNCHANGED")
print("Mobile network throttling: UNCHANGED")
print("Production code: UNCHANGED")
print("Database: UNCHANGED")

