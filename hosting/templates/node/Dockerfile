# Node.js server: Express, Fastify, Nest, Next and the like (Debian, so native modules have prebuilt binaries).
FROM node:22-slim
{{CA}}
WORKDIR /app
COPY {{DEPS}} ./
RUN {{INSTALL}}
COPY . .
{{ARGS}}
RUN {{BUILD}}
COPY --from=olymphost link.sh sqlite.list dirs.list /olymphost/
ENV NODE_ENV=production
EXPOSE {{PORT}}
CMD /olymphost/link.sh; exec {{START}}
