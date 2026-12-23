import { createNeonAuth } from '@neon/auth/next/server'

const auth = createNeonAuth({
  baseUrl: process.env.NEON_AUTH_BASE_URL!,
  cookies: { secret: process.env.NEON_AUTH_COOKIE_SECRET! },
})
export const { GET, POST, PUT, DELETE, PATCH } = auth.handler()
