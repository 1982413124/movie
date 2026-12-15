import assert from "node:assert/strict";
import { test } from "node:test";
import { seatAuthLinks } from "./seatAuth.ts";

test("login and registration keep the selected showing without accepting a redirect URL", () => {
  const links = seatAuthLinks({ from: "seats", showingId: "abc&next=/other" });
  assert.equal(links.login, "/login?from=seats&showingId=abc%26next%3D%2Fother");
  assert.equal(links.register, "/register?from=seats&showingId=abc%26next%3D%2Fother");
  assert.equal(links.seats, "/seats?showingId=abc%26next%3D%2Fother");
  assert.equal(seatAuthLinks({ from: "seats" }).seats, "/seats");
});

test("normal sign-in keeps the default destination", () => {
  assert.deepEqual(seatAuthLinks({ from: "//example.org", showingId: "2" }),
    { login: "/login", register: "/register", seats: null });
});
