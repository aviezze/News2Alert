import type { NextConfig } from "next";

/** PAGES_ONLY makes plain files, for the small copy that has no room for Node. It holds the path of instruments.csv. */
const config: NextConfig = process.env.PAGES_ONLY ? { output: "export" } : { output: "standalone", outputFileTracingRoot: __dirname };
export default config;
