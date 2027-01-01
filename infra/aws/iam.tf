# Two roles, each with only what it needs.
#   execution role: used by ECS itself to pull this one image and write to this one log group.
#   task role:      used by the app. Nothing in mock mode; in bedrock mode, InvokeModel on the listed ARNs only.

resource "aws_iam_role" "execution" {
  name               = "${var.name}-execution"
  assume_role_policy = local.ecs_assume
}

resource "aws_iam_role_policy" "execution" {
  name = "pull-image-write-logs"
  role = aws_iam_role.execution.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "EcrLogin"
        Effect   = "Allow"
        Action   = ["ecr:GetAuthorizationToken"]
        Resource = "*" # this action has no resource-level permissions
      },
      {
        Sid      = "PullThisRepository"
        Effect   = "Allow"
        Action   = ["ecr:BatchCheckLayerAvailability", "ecr:GetDownloadUrlForLayer", "ecr:BatchGetImage"]
        Resource = aws_ecr_repository.app.arn
      },
      {
        Sid      = "WriteThisLogGroup"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.app.arn}:*"
      },
    ]
  })
}

resource "aws_iam_role" "task" {
  name               = "${var.name}-task"
  assume_role_policy = local.ecs_assume
}

resource "aws_iam_role_policy" "task_bedrock" {
  count = local.bedrock ? 1 : 0
  name  = "invoke-listed-models"
  role  = aws_iam_role.task.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid      = "InvokeListedModels"
      Effect   = "Allow"
      Action   = ["bedrock:InvokeModel"] # covers the Converse API the agent uses and the Titan embeddings call
      Resource = var.bedrock_model_arns
    }]
  })
}
