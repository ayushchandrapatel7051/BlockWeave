FROM node:20-alpine

WORKDIR /app

# Copy package files
COPY package*.json ./

# Install dependencies
RUN npm ci --loglevel=error

# Copy application code
COPY . .

# Expose port
EXPOSE 3000

# Run the application
# Use 'sh -c' to ensure proper command execution on all platforms
CMD ["sh", "-c", "npm run dev"]
