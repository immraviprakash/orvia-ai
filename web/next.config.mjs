const portfolio = process.env.NEXT_PUBLIC_PORTFOLIO === "1";

export default {
  devIndicators: false,
  ...(portfolio
    ? { output: "export", images: { unoptimized: true } }
    : {
        output: "standalone",
        async rewrites() {
          return [
            { source: "/api/:path*", destination: "http://api:8000/api/:path*" },
          ];
        },
      }),
};
