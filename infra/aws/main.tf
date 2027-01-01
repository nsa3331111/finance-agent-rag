locals {
  azs          = length(var.availability_zones) > 0 ? var.availability_zones : ["${var.region}a", "${var.region}b"]
  https        = var.certificate_arn != ""
  bedrock      = var.agent_mode == "bedrock"
  app_port     = 8000
  image        = "${aws_ecr_repository.app.repository_url}:${var.image_tag}"
  log_group    = "/ecs/${var.name}"
  ecs_assume   = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "ecs-tasks.amazonaws.com" }
    }]
  })
}
