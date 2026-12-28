import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

// The auth mode is read once when the module loads, so it is set before any import runs.
vi.hoisted(() => { vi.stubEnv("VITE_AUTH_MODE", "local"); });

import { SignIn } from "./SignIn";
import { AuthProvider } from "../auth/AuthProvider";
import { renderAt } from "../test/utils";
import { serious } from "../test/axe";

beforeEach(() => { sessionStorage.clear(); });

describe("Sign-in on a personal install (no passwords)", () => {
  it("asks only for a name, keeps it as a short safe id, and has no accessibility problems", async () => {
    const { container } = renderAt(<AuthProvider><Routes><Route path="/sign-in" element={<SignIn />} /><Route path="/vehicles" element={<p>Vehicles page</p>} /></Routes></AuthProvider>, "/sign-in");
    await screen.findByRole("heading", { name: "Who is driving?" });
    expect(screen.getByText(/no passwords/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Password")).toBeNull();
    expect(await serious(container)).toEqual([]);
    await userEvent.type(screen.getByLabelText("Your name"), "Abhinav R!");
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByText("Vehicles page")).toBeInTheDocument();
    expect(sessionStorage.getItem("fuelprint.dev-user")).toBe("abhinavr");
  });
});
