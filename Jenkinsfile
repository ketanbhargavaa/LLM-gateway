pipeline {
    agent any

    options {
        timestamps()
        timeout(time: 20, unit: 'MINUTES')
        disableConcurrentBuilds()
        buildDiscarder(logRotator(numToKeepStr: '10', artifactNumToKeepStr: '5'))
    }

    parameters {
        choice(name: 'ENVIRONMENT', choices: ['dev', 'prod'], description: 'Target AWS environment')
        booleanParam(name: 'SKIP_DEPLOY', defaultValue: false, description: 'Run lint, tests, build, and scan without pushing or deploying')
    }

    environment {
        AWS_REGION      = 'us-east-1'
        PROJECT_NAME    = 'llm-gateway'
        ECR_REPO        = "${PROJECT_NAME}-${params.ENVIRONMENT}"
        ECS_CLUSTER     = "${PROJECT_NAME}-${params.ENVIRONMENT}-cluster"
        ECS_SERVICE     = "${PROJECT_NAME}-${params.ENVIRONMENT}-service"
        DOCKER_BUILDKIT = '1'
        VENV_DIR        = '.venv-ci'
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
                script {
                    env.SHORT_SHA   = sh(script: 'git rev-parse --short HEAD', returnStdout: true).trim()
                    env.IMAGE_TAG   = "${env.SHORT_SHA}-${env.BUILD_NUMBER}"
                    env.LOCAL_IMAGE = "${env.ECR_REPO}:${env.IMAGE_TAG}"
                }
            }
        }

        stage('Lint') {
            steps {
                sh '''
                    python3 -m venv "${VENV_DIR}"
                    "${VENV_DIR}/bin/pip" install --quiet --upgrade pip
                    "${VENV_DIR}/bin/pip" install --quiet -e ".[dev]"
                    "${VENV_DIR}/bin/ruff" check .
                    "${VENV_DIR}/bin/ruff" format --check .
                '''
            }
        }

        stage('Test & Coverage') {
            steps {
                sh '''
                    "${VENV_DIR}/bin/pytest" -q \
                        --cov \
                        --cov-report=term-missing \
                        --cov-report=xml:coverage.xml \
                        --junitxml=junit.xml
                '''
            }
        }

        stage('Build Image') {
            steps {
                sh '''
                    docker build -t "${LOCAL_IMAGE}" .
                '''
            }
        }

        stage('Trivy Image Scan') {
            steps {
                sh '''
                    if command -v trivy >/dev/null 2>&1; then
                        trivy image --exit-code 1 --severity CRITICAL,HIGH --ignore-unfixed --no-progress "${LOCAL_IMAGE}"
                    else
                        docker run --rm \
                            -v /var/run/docker.sock:/var/run/docker.sock \
                            -v "${HOME}/.cache/trivy:/root/.cache" \
                            aquasec/trivy:0.58.1 image \
                            --exit-code 1 --severity CRITICAL,HIGH --ignore-unfixed --no-progress "${LOCAL_IMAGE}"
                    fi
                '''
            }
        }

        stage('Push to ECR') {
            when {
                allOf {
                    expression { return !params.SKIP_DEPLOY }
                    anyOf {
                        branch 'main'
                        branch 'master'
                        expression { return env.BRANCH_NAME == null }
                    }
                }
            }
            steps {
                withCredentials([[$class: 'AmazonWebServicesCredentialsBinding', credentialsId: 'aws-credentials']]) {
                    script {
                        env.AWS_ACCOUNT_ID = sh(
                            script: 'aws sts get-caller-identity --query Account --output text',
                            returnStdout: true
                        ).trim()
                        env.ECR_REGISTRY = "${env.AWS_ACCOUNT_ID}.dkr.ecr.${env.AWS_REGION}.amazonaws.com"
                        env.REMOTE_IMAGE = "${env.ECR_REGISTRY}/${env.ECR_REPO}:${env.IMAGE_TAG}"
                        env.REMOTE_LATEST = "${env.ECR_REGISTRY}/${env.ECR_REPO}:latest"
                    }
                    sh '''
                        aws ecr get-login-password --region "${AWS_REGION}" | \
                            docker login --username AWS --password-stdin "${ECR_REGISTRY}"
                        docker tag "${LOCAL_IMAGE}" "${REMOTE_IMAGE}"
                        docker tag "${LOCAL_IMAGE}" "${REMOTE_LATEST}"
                        docker push "${REMOTE_IMAGE}"
                        docker push "${REMOTE_LATEST}"
                    '''
                }
            }
        }

        stage('Deploy to ECS') {
            when {
                allOf {
                    expression { return !params.SKIP_DEPLOY }
                    anyOf {
                        branch 'main'
                        branch 'master'
                        expression { return env.BRANCH_NAME == null }
                    }
                }
            }
            steps {
                withCredentials([[$class: 'AmazonWebServicesCredentialsBinding', credentialsId: 'aws-credentials']]) {
                    sh '''
                        TASK_DEF_ARN=$(aws ecs describe-services \
                            --region "${AWS_REGION}" \
                            --cluster "${ECS_CLUSTER}" \
                            --services "${ECS_SERVICE}" \
                            --query 'services[0].taskDefinition' \
                            --output text)

                        aws ecs describe-task-definition \
                            --region "${AWS_REGION}" \
                            --task-definition "${TASK_DEF_ARN}" \
                            --query 'taskDefinition' \
                            --output json > current-task-def.json

                        python3 - <<'PY'
import json, os

with open("current-task-def.json") as f:
    td = json.load(f)

for key in (
    "taskDefinitionArn",
    "revision",
    "status",
    "requiresAttributes",
    "compatibilities",
    "registeredAt",
    "registeredBy",
):
    td.pop(key, None)

td["containerDefinitions"][0]["image"] = os.environ["REMOTE_IMAGE"]

with open("new-task-def.json", "w") as f:
    json.dump(td, f)
PY

                        NEW_TASK_DEF_ARN=$(aws ecs register-task-definition \
                            --region "${AWS_REGION}" \
                            --cli-input-json file://new-task-def.json \
                            --query 'taskDefinition.taskDefinitionArn' \
                            --output text)

                        aws ecs update-service \
                            --region "${AWS_REGION}" \
                            --cluster "${ECS_CLUSTER}" \
                            --service "${ECS_SERVICE}" \
                            --task-definition "${NEW_TASK_DEF_ARN}" \
                            --force-new-deployment >/dev/null

                        aws ecs wait services-stable \
                            --region "${AWS_REGION}" \
                            --cluster "${ECS_CLUSTER}" \
                            --services "${ECS_SERVICE}"
                    '''
                }
            }
        }

        stage('Smoke Check') {
            when {
                allOf {
                    expression { return !params.SKIP_DEPLOY }
                    anyOf {
                        branch 'main'
                        branch 'master'
                        expression { return env.BRANCH_NAME == null }
                    }
                }
            }
            steps {
                withCredentials([[$class: 'AmazonWebServicesCredentialsBinding', credentialsId: 'aws-credentials']]) {
                    sh '''
                        ALB_DNS=$(aws elbv2 describe-load-balancers \
                            --region "${AWS_REGION}" \
                            --names "${PROJECT_NAME}-${ENVIRONMENT}-alb" \
                            --query 'LoadBalancers[0].DNSName' \
                            --output text)
                        curl -fsS --retry 5 --retry-delay 5 "http://${ALB_DNS}/health"
                    '''
                }
            }
        }
    }

    post {
        always {
            junit allowEmptyResults: true, testResults: 'junit.xml'
            sh '''
                docker rmi "${LOCAL_IMAGE}" "${REMOTE_IMAGE}" "${REMOTE_LATEST}" 2>/dev/null || true
                rm -f current-task-def.json new-task-def.json junit.xml coverage.xml
            '''
        }
    }
}
