export default {
  output: "standalone",
  devIndicators: false,
  async rewrites() {
    return [
      { source: "/api/:path*", destination: "http://api:8000/api/:path*" },
    ];
  },
};
