/** @type {import('next').NextConfig} */

const BACKEND = process.env.BACKEND_URL || "http://localhost:8000";

const nextConfig = {
  output: "standalone",
  async rewrites() {
    return [
      { source: "/auth/:path*", destination: `${BACKEND}/auth/:path*` },
      { source: "/health",      destination: `${BACKEND}/health`      },
    ];
  },
};

module.exports = nextConfig;
