import assert from "node:assert/strict";
import test from "node:test";
import { inviteUrl, readAuthLink, signupProblem, withoutAuthParams } from "../src/authLinks.js";

const TOKEN = "AXZAMp6sOUhFCYI4OexbdPPtAcHK1uKv7j6mkDvOj8E";

test("readAuthLink nhận verify và reset", () => {
  assert.deepEqual(readAuthLink(`?verify=${TOKEN}`), { kind: "verify", token: TOKEN });
  assert.deepEqual(readAuthLink(`?x=1&reset=${TOKEN}`), { kind: "reset", token: TOKEN });
  assert.equal(readAuthLink(""), null);
  assert.equal(readAuthLink("?verify="), null);
  assert.equal(readAuthLink("?verify=ngan"), null);
  assert.equal(readAuthLink("?verify=<script>alert(1)</script>aaaaaaaa"), null);
});

test("withoutAuthParams bỏ token, giữ tham số khác", () => {
  assert.equal(withoutAuthParams("/", `?verify=${TOKEN}`), "/");
  assert.equal(withoutAuthParams("/", `?a=1&reset=${TOKEN}`), "/?a=1");
});

test("signupProblem", () => {
  const ok = { email: "a@b.vn", username: "mai_1", password: "12345678", accept: true };
  assert.equal(signupProblem(ok), "");
  assert.match(signupProblem({ ...ok, email: "abc" }), /Email/);
  assert.match(signupProblem({ ...ok, username: "a b" }), /Username/);
  assert.match(signupProblem({ ...ok, username: "ab" }), /Username/);
  assert.match(signupProblem({ ...ok, password: "1234567" }), /Mật khẩu/);
  assert.match(signupProblem({ ...ok, accept: false }), /đồng ý/);
});

test("link mời kết bạn", () => {
  assert.deepEqual(readAuthLink(`?invite=${TOKEN}`), { kind: "invite", token: TOKEN });
  assert.equal(withoutAuthParams("/", `?invite=${TOKEN}`), "/");
  assert.equal(inviteUrl("https://mealmeal.app/", "abcdefghijkl"), "https://mealmeal.app/?invite=abcdefghijkl");
  assert.equal(inviteUrl("http://localhost:8000", "abcdefghijkl"), "http://localhost:8000/?invite=abcdefghijkl");
});
