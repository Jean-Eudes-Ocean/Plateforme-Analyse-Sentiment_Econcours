FROM node:22-alpine AS build
WORKDIR /app

ENV NG_FORCE_NO_NODE_CHECK=1

COPY package*.json ./
RUN npm install

COPY . .
RUN npm run build

FROM nginx:alpine
# Copier la configuration nginx pour Angular (redirection vers index.html)
COPY nginx.conf /etc/nginx/conf.d/default.conf
# Copier les fichiers compilés
COPY --from=build /app/dist/frontend/browser /usr/share/nginx/html

EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
