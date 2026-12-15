/** @type {import('next').NextConfig} */

const nextConfig = {
  reactStrictMode: true,

  skipTrailingSlashRedirect: true,

  async rewrites() {
    const target = (
      process.env.DJANGO_API_ORIGIN ||
      "http://127.0.0.1:8000"
    ).replace(/\/+$/, "");

    return [
      {
        source: "/api/v1/:path*",
        destination: `${target}/api/v1/:path*/`,
      },
    ];
  },
};

export default nextConfig;