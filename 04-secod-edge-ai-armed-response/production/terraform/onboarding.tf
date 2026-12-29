data "archive_file" "onboarding_zip" {
  type        = "zip"
  source_file = "${path.module}/../lambda/onboarding_portal.py"
  output_path = "${path.module}/onboarding_portal.zip"
}

resource "aws_lambda_function" "onboarding_portal" {
  function_name    = "secod-nvr-onboarding-portal"
  role             = aws_iam_role.lambda_exec_role.arn
  handler          = "onboarding_portal.lambda_handler"
  runtime          = "python3.12"
  timeout          = 15
  filename         = data.archive_file.onboarding_zip.output_path
  source_code_hash = data.archive_file.onboarding_zip.output_base64sha256

  environment {
    variables = {
      SUBSCRIPTIONS_TABLE = aws_dynamodb_table.tenant_subscriptions.name
      EVIDENCE_BUCKET     = aws_s3_bucket.evidence_vault.id
      SQS_FIFO_URL        = aws_sqs_queue.incident_queue.url
      TENANT_ROLE_ARN     = aws_iam_role.edge_tenant_role.arn
      ACTION_SECRET       = random_id.suffix.hex
    }
  }
}

resource "aws_apigatewayv2_integration" "onboarding_int" {
  api_id                 = aws_apigatewayv2_api.owner_action_api.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.onboarding_portal.invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "onboard_get" {
  api_id    = aws_apigatewayv2_api.owner_action_api.id
  route_key = "GET /onboard"
  target    = "integrations/${aws_apigatewayv2_integration.onboarding_int.id}"
}

resource "aws_apigatewayv2_route" "onboard_post" {
  api_id    = aws_apigatewayv2_api.owner_action_api.id
  route_key = "POST /onboard"
  target    = "integrations/${aws_apigatewayv2_integration.onboarding_int.id}"
}

resource "aws_lambda_permission" "allow_apigw_onboard" {
  statement_id  = "AllowAPIGatewayInvokeOnboard"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.onboarding_portal.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.owner_action_api.execution_arn}/*/*"
}

output "onboarding_portal_url" {
  value = "${aws_apigatewayv2_stage.default_stage.invoke_url}/onboard"
}

resource "aws_iam_role_policy" "onboard_ses_verify" {
  name = "secod-onboard-ses-verify"
  role = aws_iam_role.lambda_exec_role.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["ses:VerifyEmailIdentity"]
      Resource = "*"
    }]
  })
}
