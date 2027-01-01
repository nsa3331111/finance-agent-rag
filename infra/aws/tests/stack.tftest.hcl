# terraform test runs these against a mocked AWS provider: no account, no credentials, nothing created.
#   cd infra/aws && terraform init -backend=false && terraform test

# The AWS provider still checks that ARNs look like ARNs, so the mock hands out well-formed fake ones.
mock_provider "aws" {
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::111122223333:role/mock" }
  }
  mock_resource "aws_cloudwatch_log_group" {
    defaults = { arn = "arn:aws:logs:eu-central-1:111122223333:log-group:mock" }
  }
  mock_resource "aws_ecr_repository" {
    defaults = {
      arn            = "arn:aws:ecr:eu-central-1:111122223333:repository/finance-agent-rag"
      repository_url = "111122223333.dkr.ecr.eu-central-1.amazonaws.com/finance-agent-rag"
    }
  }
  mock_resource "aws_lb" {
    defaults = {
      arn      = "arn:aws:elasticloadbalancing:eu-central-1:111122223333:loadbalancer/app/finance-agent-rag/0123456789abcdef"
      dns_name = "finance-agent-rag-123.eu-central-1.elb.amazonaws.com"
    }
  }
  mock_resource "aws_lb_target_group" {
    defaults = { arn = "arn:aws:elasticloadbalancing:eu-central-1:111122223333:targetgroup/finance-agent-rag/0123456789abcdef" }
  }
  mock_resource "aws_lb_listener" {
    defaults = { arn = "arn:aws:elasticloadbalancing:eu-central-1:111122223333:listener/app/finance-agent-rag/0123456789abcdef/0123456789abcdef" }
  }
  mock_resource "aws_ecs_cluster" {
    defaults = {
      id  = "arn:aws:ecs:eu-central-1:111122223333:cluster/finance-agent-rag"
      arn = "arn:aws:ecs:eu-central-1:111122223333:cluster/finance-agent-rag"
    }
  }
  mock_resource "aws_ecs_task_definition" {
    defaults = { arn = "arn:aws:ecs:eu-central-1:111122223333:task-definition/finance-agent-rag:1" }
  }
}

run "mock_mode_task_role_has_no_permissions" {
  command = apply

  assert {
    condition     = length(aws_iam_role_policy.task_bedrock) == 0
    error_message = "In mock mode the app's role must grant nothing."
  }

  assert {
    condition     = !contains([for e in jsondecode(aws_ecs_task_definition.app.container_definitions)[0].environment : e.name], "BEDROCK_MODEL_ID")
    error_message = "Mock mode should not pass a model ID."
  }

  assert {
    condition     = contains([for e in jsondecode(aws_ecs_task_definition.app.container_definitions)[0].environment : "${e.name}=${e.value}"], "AWS_REGION=eu-central-1")
    error_message = "The app must be told its region, or its Bedrock client calls us-east-1."
  }
}

run "execution_role_is_scoped_to_this_repository_and_log_group" {
  command = apply

  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.execution.policy).Statement :
      s.Resource != "*" || s.Action == ["ecr:GetAuthorizationToken"]
    ])
    error_message = "Only ecr:GetAuthorizationToken may use Resource \"*\" (it has no resource-level permissions)."
  }

  assert {
    condition = anytrue([
      for s in jsondecode(aws_iam_role_policy.execution.policy).Statement :
      s.Resource == aws_ecr_repository.app.arn
    ])
    error_message = "Image pull must be limited to this stack's ECR repository."
  }
}

run "container_is_non_root_and_read_only" {
  command = apply

  assert {
    condition     = jsondecode(aws_ecs_task_definition.app.container_definitions)[0].user == "10001:10001"
    error_message = "The container must run as the image's non-root user."
  }

  assert {
    condition     = jsondecode(aws_ecs_task_definition.app.container_definitions)[0].readonlyRootFilesystem
    error_message = "The root filesystem must be read-only."
  }

  assert {
    condition     = jsondecode(aws_ecs_task_definition.app.container_definitions)[0].linuxParameters.capabilities.drop == ["ALL"]
    error_message = "All Linux capabilities must be dropped."
  }
}

run "tasks_only_accept_traffic_from_the_load_balancer" {
  command = apply

  assert {
    condition     = aws_vpc_security_group_ingress_rule.task_from_alb.referenced_security_group_id == aws_security_group.alb.id
    error_message = "The task security group must admit only the ALB's security group."
  }

  assert {
    condition     = aws_vpc_security_group_ingress_rule.task_from_alb.from_port == 8000 && aws_vpc_security_group_ingress_rule.task_from_alb.to_port == 8000
    error_message = "Only the app port should be open on the tasks."
  }

  assert {
    condition     = aws_ecr_repository.app.image_tag_mutability == "IMMUTABLE"
    error_message = "Image tags must be immutable so a rollback is exact."
  }
}

run "http_only_without_a_certificate" {
  command = apply

  assert {
    condition     = length(aws_lb_listener.https) == 0 && aws_lb_listener.http.default_action[0].type == "forward"
    error_message = "With no certificate, port 80 should serve the app and no HTTPS listener should exist."
  }
}

run "https_redirects_when_a_certificate_is_given" {
  command = apply

  variables {
    certificate_arn = "arn:aws:acm:eu-central-1:111122223333:certificate/00000000-0000-0000-0000-000000000000"
  }

  assert {
    condition     = length(aws_lb_listener.https) == 1 && aws_lb_listener.http.default_action[0].type == "redirect"
    error_message = "With a certificate, port 80 must redirect to the HTTPS listener."
  }

  assert {
    condition     = startswith(output.url, "https://")
    error_message = "The URL output should be https."
  }
}

run "bedrock_mode_grants_invoke_on_the_listed_models_only" {
  command = apply

  variables {
    agent_mode         = "bedrock"
    bedrock_model_id   = "example.model-v1:0"
    bedrock_model_arns = ["arn:aws:bedrock:eu-central-1::foundation-model/example.model-v1:0"]
  }

  assert {
    condition     = jsondecode(aws_iam_role_policy.task_bedrock[0].policy).Statement[0].Action == ["bedrock:InvokeModel"]
    error_message = "The app may only invoke models."
  }

  assert {
    condition     = jsondecode(aws_iam_role_policy.task_bedrock[0].policy).Statement[0].Resource == ["arn:aws:bedrock:eu-central-1::foundation-model/example.model-v1:0"]
    error_message = "InvokeModel must be limited to the listed ARNs."
  }
}

run "bedrock_mode_without_model_arns_is_refused" {
  command = plan

  variables {
    agent_mode       = "bedrock"
    bedrock_model_id = "example.model-v1:0"
  }

  expect_failures = [var.bedrock_model_arns]
}

run "wildcard_model_arns_are_refused" {
  command = plan

  variables {
    agent_mode         = "bedrock"
    bedrock_model_id   = "example.model-v1:0"
    bedrock_model_arns = ["arn:aws:bedrock:eu-central-1::foundation-model/*"]
  }

  expect_failures = [var.bedrock_model_arns]
}

run "guide_first_run_settings" {
  command = apply

  # The settings docs/deploy-aws.md uses for the first deploy.
  variables {
    region              = "eu-central-1"
    agent_mode          = "mock"
    container_insights  = false
    force_delete_images = true
    allowed_cidrs       = ["203.0.113.10/32"]
    image_tag           = "abc1234"
  }

  assert {
    condition     = one(aws_ecs_cluster.main.setting).value == "disabled"
    error_message = "container_insights = false should turn Container Insights off."
  }

  assert {
    condition     = keys(aws_vpc_security_group_ingress_rule.alb_http) == ["203.0.113.10/32"]
    error_message = "allowed_cidrs should be the only source allowed into the load balancer."
  }

  assert {
    condition     = endswith(jsondecode(aws_ecs_task_definition.app.container_definitions)[0].image, "/finance-agent-rag:abc1234")
    error_message = "The task should run the pushed tag."
  }
}
