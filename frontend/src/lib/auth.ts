/**
 * Authenticate against Amazon Cognito User Pool using USER_PASSWORD_AUTH
 * (enabled on WasteLensUserPool WebClient in infra/wastelens_stack.py).
 */
export async function signInCognito(params: {
  userPoolId: string
  userPoolClientId: string
  email: string
  password: string
}): Promise<string> {
  const region = params.userPoolId.split('_')[0]
  if (!region || !params.userPoolClientId) {
    throw new Error('Missing Cognito User Pool configuration')
  }

  const resp = await fetch(`https://cognito-idp.${region}.amazonaws.com/`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/x-amz-json-1.1',
      'X-Amz-Target': 'AWSCognitoIdentityProviderService.InitiateAuth',
    },
    body: JSON.stringify({
      AuthFlow: 'USER_PASSWORD_AUTH',
      ClientId: params.userPoolClientId,
      AuthParameters: {
        USERNAME: params.email,
        PASSWORD: params.password,
      },
    }),
  })

  const data = (await resp.json()) as {
    AuthenticationResult?: { IdToken?: string }
    message?: string
  }

  if (!resp.ok || !data.AuthenticationResult?.IdToken) {
    throw new Error(data.message || 'Cognito authentication failed')
  }

  return data.AuthenticationResult.IdToken
}
