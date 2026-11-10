// Minimal vitest config for the scripts/prove-*.test.tsx visual proofs:
// only the "@" alias, none of the app dev-server plugins.
import path from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

export default defineConfig({
  root,
  resolve: {
    alias: [{ find: "@", replacement: path.resolve(root, "./src") }],
  },
  test: {
    include: ["scripts/prove-*.test.tsx"],
    environment: "node",
  },
});
