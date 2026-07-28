FROM node:20-alpine AS build
WORKDIR /app

COPY package*.json ./
RUN npm install

COPY . .
RUN npm run build --configuration production

FROM nginx:alpine
# Copier la configuration nginx pour Angular (redirection vers index.html)
COPY nginx.conf /etc/nginx/conf.d/default.conf
# Copier les fichiers compilés
COPY --from=build /app/dist/frontend/browser /usr/share/nginx/html

EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
