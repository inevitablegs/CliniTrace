/** @type {import('next').NextConfig} */
const nextConfig = {
  // Static export: `npm run build` writes frontend/out, which FastAPI serves at /.
  output: "export",
  images: { unoptimized: true },
  reactStrictMode: true,
};

export default nextConfig;
