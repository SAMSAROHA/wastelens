import { useState, type FormEvent } from 'react'
import { Cloud } from 'lucide-react'
import { signInCognito } from '@/lib/auth'
import { useWasteLens } from '@/context/wastelens-provider'
import { Button } from '@/components/ui/button'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

export function SignInPage() {
  const { config, setToken } = useWasteLens()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    if (!config) return
    setError('')
    setSubmitting(true)
    try {
      const jwt = await signInCognito({
        userPoolId: config.userPoolId,
        userPoolClientId: config.userPoolClientId,
        email,
        password,
      })
      setToken(jwt)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sign-in failed')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className='flex min-h-svh flex-col items-center justify-center bg-muted/40 p-6'>
      <div className='mb-6 flex items-center gap-2.5'>
        <div className='flex size-9 items-center justify-center rounded-lg bg-primary text-primary-foreground'>
          <Cloud className='size-5' />
        </div>
        <span className='text-xl font-semibold tracking-tight'>WasteLens</span>
      </div>

      <Card className='w-full max-w-sm'>
        <CardHeader>
          <CardTitle className='text-lg'>Sign in</CardTitle>
          <CardDescription>
            Sign in with your Cognito account to inspect and remediate AWS cost findings.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit} className='grid gap-4'>
            <div className='grid gap-2'>
              <Label htmlFor='email'>Email</Label>
              <Input
                id='email'
                type='email'
                placeholder='engineer@company.com'
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                autoFocus
              />
            </div>
            <div className='grid gap-2'>
              <Label htmlFor='password'>Password</Label>
              <Input
                id='password'
                type='password'
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            </div>
            {error && <p className='text-sm text-destructive'>{error}</p>}
            <Button type='submit' className='w-full' disabled={submitting}>
              {submitting ? 'Signing in…' : 'Sign in'}
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  )
}
