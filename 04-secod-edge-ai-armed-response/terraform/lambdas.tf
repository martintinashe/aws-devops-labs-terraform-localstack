resource "aws_iam_role" "lambda_exec_role" {
  name = "secod-nvr-lambda-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role" "scheduler_role" {
  name = "secod-nvr-scheduler-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "scheduler.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "scheduler_invoke_lambda" {
  name = "secod-nvr-scheduler-invoke"
  role = aws_iam_role.scheduler_role.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["lambda:InvokeFunction"]
      Resource = aws_lambda_function.action_handler.arn
    }]
  })
}

resource "aws_iam_role_policy" "lambda_least_privilege" {
  name = "secod-nvr-lambda-policy"
  role = aws_iam_role.lambda_exec_role.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "arn:aws:logs:*:*:*"
      },
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject"]
        Resource = "${aws_s3_bucket.evidence_vault.arn}/*"
      },
      {
        Effect   = "Allow"
        Action   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes", "sqs:SendMessage"]
        Resource = aws_sqs_queue.incident_queue.arn
      },
      {
        Effect = "Allow"
        Action = [
          "dynamodb:GetItem", "dynamodb:UpdateItem", "dynamodb:PutItem", "dynamodb:Scan",
          "dynamodb:GetRecords", "dynamodb:GetShardIterator", "dynamodb:DescribeStream", "dynamodb:ListStreams"
        ]
        Resource = [
          aws_dynamodb_table.site_heartbeats.arn,
          "${aws_dynamodb_table.site_heartbeats.arn}/stream/*",
          aws_dynamodb_table.tenant_subscriptions.arn,
          aws_dynamodb_table.incidents_log.arn
        ]
      },
      {
        Effect   = "Allow"
        Action   = ["bedrock:InvokeModel"]
        Resource = "*"
      },
      {
        Effect   = "Allow"
        Action   = ["ses:SendEmail", "ses:SendRawEmail"]
        Resource = "*"
      },
      {
        Effect   = "Allow"
        Action   = ["scheduler:CreateSchedule", "scheduler:DeleteSchedule"]
        Resource = "*"
      },
      {
        Effect   = "Allow"
        Action   = ["iam:PassRole"]
        Resource = aws_iam_role.scheduler_role.arn
      }
    ]
  })
}

data "archive_file" "alert_zip" {
  type        = "zip"
  source_file = "${path.module}/../lambda/alert_dispatcher.py"
  output_path = "${path.module}/build/alert_dispatcher.zip"
}

data "archive_file" "action_zip" {
  type        = "zip"
  source_file = "${path.module}/../lambda/action_handler.py"
  output_path = "${path.module}/build/action_handler.zip"
}

data "archive_file" "deadman_zip" {
  type        = "zip"
  source_file = "${path.module}/../lambda/deadman_switch.py"
  output_path = "${path.module}/build/deadman_switch.zip"
}

resource "aws_lambda_function" "action_handler" {
  filename         = data.archive_file.action_zip.output_path
  function_name    = "secod-nvr-action-handler"
  role             = aws_iam_role.lambda_exec_role.arn
  handler          = "action_handler.lambda_handler"
  runtime          = "python3.12"
  timeout          = 15
  source_code_hash = data.archive_file.action_zip.output_base64sha256

  environment {
    variables = {
      INCIDENTS_TABLE         = aws_dynamodb_table.incidents_log.name
      SUBSCRIPTIONS_TABLE     = aws_dynamodb_table.tenant_subscriptions.name
      EVIDENCE_BUCKET         = aws_s3_bucket.evidence_vault.id
      SENDER_EMAIL            = var.sender_email
      SECURICO_DISPATCH_EMAIL = var.securico_dispatch_email
      ACTION_SECRET           = random_id.suffix.hex
      ACTION_API_URL          = "${aws_apigatewayv2_stage.default_stage.invoke_url}/action"
      PRESIGNED_URL_TTL       = "900"
    }
  }
}

resource "aws_lambda_function" "alert_dispatcher" {
  filename         = data.archive_file.alert_zip.output_path
  function_name    = "secod-nvr-alert-dispatcher"
  role             = aws_iam_role.lambda_exec_role.arn
  handler          = "alert_dispatcher.lambda_handler"
  runtime          = "python3.12"
  timeout          = 30
  source_code_hash = data.archive_file.alert_zip.output_base64sha256

  environment {
    variables = {
      EVIDENCE_BUCKET         = aws_s3_bucket.evidence_vault.id
      SUBSCRIPTIONS_TABLE     = aws_dynamodb_table.tenant_subscriptions.name
      INCIDENTS_TABLE         = aws_dynamodb_table.incidents_log.name
      SENDER_EMAIL            = var.sender_email
      SECURICO_DISPATCH_EMAIL = var.securico_dispatch_email
      ACTION_API_URL          = "${aws_apigatewayv2_api.owner_action_api.api_endpoint}/action"
      ACTION_HANDLER_ARN      = aws_lambda_function.action_handler.arn
      SCHEDULER_ROLE_ARN      = aws_iam_role.scheduler_role.arn
      ACTION_SECRET           = random_id.suffix.hex
      ACTION_API_URL          = "${aws_apigatewayv2_stage.default_stage.invoke_url}/action"
      PRESIGNED_URL_TTL       = "900"
    }
  }
}

resource "aws_lambda_event_source_mapping" "sqs_to_alert" {
  event_source_arn = aws_sqs_queue.incident_queue.arn
  function_name    = aws_lambda_function.alert_dispatcher.arn
  batch_size       = 1
}

resource "aws_lambda_function" "deadman_switch" {
  filename         = data.archive_file.deadman_zip.output_path
  function_name    = "secod-nvr-deadman-switch"
  role             = aws_iam_role.lambda_exec_role.arn
  handler          = "deadman_switch.lambda_handler"
  runtime          = "python3.12"
  timeout          = 20
  source_code_hash = data.archive_file.deadman_zip.output_base64sha256

  environment {
    variables = {
      EVIDENCE_BUCKET         = aws_s3_bucket.evidence_vault.id
      SUBSCRIPTIONS_TABLE     = aws_dynamodb_table.tenant_subscriptions.name
      SENDER_EMAIL            = var.sender_email
      SECURICO_DISPATCH_EMAIL = var.securico_dispatch_email
      PRESIGNED_URL_TTL       = "900"
    }
  }
}

resource "aws_lambda_event_source_mapping" "ddb_ttl_to_deadman" {
  event_source_arn  = aws_dynamodb_table.site_heartbeats.stream_arn
  function_name     = aws_lambda_function.deadman_switch.arn
  starting_position = "LATEST"

  filter_criteria {
    filter {
      pattern = jsonencode({
        eventName = ["REMOVE"]
        userIdentity = {
          type        = ["Service"]
          principalId = ["dynamodb.amazonaws.com"]
        }
      })
    }
  }
}

resource "aws_apigatewayv2_api" "owner_action_api" {
  name          = "secod-nvr-owner-action-api"
  protocol_type = "HTTP"
}

resource "aws_apigatewayv2_integration" "action_lambda_int" {
api_id                 = aws_apigatewayv2_api.owner_action_api.id
integration_type       = "AWS_PROXY"
integration_uri        = aws_lambda_function.action_handler.invoke_arn
payload_format_version = "2.0"
}
resource "aws_apigatewayv2_route" "action_route" {
api_id    = aws_apigatewayv2_api.owner_action_api.id
route_key = "GET /action"
target    = "integrations/${aws_apigatewayv2_integration.action_lambda_int.id}"
}
resource "aws_apigatewayv2_stage" "default_stage" {
api_id      = aws_apigatewayv2_api.owner_action_api.id
name        = "$default"
auto_deploy = true
}
resource "aws_lambda_permission" "allow_apigw" {
statement_id  = "AllowExecutionFromAPIGateway"
action        = "lambda:InvokeFunction"
function_name = aws_lambda_function.action_handler.function_name
principal     = "apigateway.amazonaws.com"
source_arn    = "${aws_apigatewayv2_api.owner_action_api.execution_arn}//"
}
output "evidence_bucket_name" {
value = aws_s3_bucket.evidence_vault.id
}
output "sqs_fifo_queue_url" {
value = aws_sqs_queue.incident_queue.url
}
output "owner_action_api_url" {
value = "${aws_apigatewayv2_api.owner_action_api.api_endpoint}/action"
}
