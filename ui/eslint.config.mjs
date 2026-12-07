import nextCoreWebVitals from "eslint-config-next/core-web-vitals";
import { defineConfig, globalIgnores } from "eslint/config";

export default defineConfig([
  ...nextCoreWebVitals,
  // These two keep callbacks in refs written during render; changing that is a refactor, not a lint fix.
  {
    files: ["components/perspective-card.tsx", "components/assistant-ui/elements/markdown-text.tsx"],
    rules: { "react-hooks/refs": "off", "react-hooks/set-state-in-effect": "off" },
  },
  // public/ holds the Perspective files copied from node_modules.
  globalIgnores([".next/**", "public/**", "next-env.d.ts"]),
]);
