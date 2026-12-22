import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  {
    // three.js scene objects (materials, uniforms, controls) are mutable by design and are
    // updated every frame inside useFrame; the React Compiler purity rules do not apply there.
    files: ["scene/**/*.tsx"],
    rules: { "react-hooks/immutability": "off", "react-hooks/refs": "off" },
  },
  // Override default ignores of eslint-config-next.
  globalIgnores([
    // Default ignores of eslint-config-next:
    ".next/**",
    "out/**",
    "farmer-app/.next/**",
    "farmer-app/out/**",
    "farmer-app/next-env.d.ts",
    "build/**",
    "next-env.d.ts",
  ]),
]);

export default eslintConfig;
