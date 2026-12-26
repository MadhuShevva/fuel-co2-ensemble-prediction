import { execFileSync } from "node:child_process";
import { mkdirSync } from "node:fs";

export default function setup() {
  mkdirSync("test-results", { recursive: true });
  execFileSync("python", ["../scripts/make_e2e_log.py", "test-results/trip.csv", "test-results/torque.csv"], { stdio: "inherit" });
}
