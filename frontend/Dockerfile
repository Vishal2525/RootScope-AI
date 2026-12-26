# Stage 1: Build React application

FROM node:22-alpine AS builder

WORKDIR /app

# Copy dependency manifests first
COPY package.json package-lock.json ./

# Install dependencies from lockfile
RUN npm ci

# Copy frontend source code
COPY . .

# Generate optimized production build
RUN npm run build


# Stage 2: Serve using Nginx

FROM nginx:alpine

# Copy custom Nginx configuration
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --chmod=755 configure-origin.sh /docker-entrypoint.d/40-rootscope-origin.sh

# Copy only compiled frontend files
COPY --from=builder /app/dist /usr/share/nginx/html

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]