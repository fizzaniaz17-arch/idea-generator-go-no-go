pipeline {
  agent any
  environment { TAG = "${env.GIT_COMMIT.take(7)}" }
  stages {
    stage('Test') { steps { sh 'python -m pytest -q' } }
    stage('Build') { steps { sh 'docker build -t gateway:$TAG -f services/gateway/Dockerfile .' } }
    stage('Push') { steps { sh './scripts/push_images.sh $TAG' } }
    stage('Deploy') { steps { sh 'kubectl set image deploy/gateway gateway=registry/gateway:$TAG -n idea-validator' } }
    stage('Smoke') { steps { sh './scripts/smoke_test.sh' } }
  }
  post { failure { echo 'Pipeline failed; deployment stopped.' } }
}
