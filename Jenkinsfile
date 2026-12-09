pipeline {
  agent any
  environment {
    TAG = "${env.GIT_COMMIT.take(7)}"
    NAMESPACE = "idea-validator"
    DEPLOYED = "false"
  }
  stages {
    stage('Test') {
      steps {
        sh 'python -m pip install -r requirements-dev.txt'
        sh 'python -m ruff check .'
        sh 'python -m pytest -q'
      }
    }
    stage('Retrieval & Evaluation Gate') {
      steps {
        sh 'python -m eval.retrieval.validate_review --csv eval/retrieval/source_derived/source-derived-review.csv'
        sh 'python -m eval.retrieval.evaluate --cards eval/retrieval/cards.json --queries eval/retrieval/queries.jsonl'
      }
    }
    stage('Build') {
      steps {
        sh 'sh scripts/build_images.sh "$TAG"'
      }
    }
    stage('Push') {
      steps {
        sh 'sh scripts/push_images.sh "$TAG" "$IMAGE_PREFIX"'
      }
    }
    stage('Deploy') {
      steps {
        sh 'sh scripts/deploy_k8s.sh "$TAG" "$IMAGE_PREFIX"'
        script { env.DEPLOYED = "true" }
      }
    }
    stage('Smoke') {
      steps {
        sh 'python scripts/smoke_test.py'
        sh 'python scripts/test_network_policy.py'
      }
    }
  }
  post {
    failure {
      script {
        if (env.DEPLOYED == 'true') {
          sh 'sh scripts/rollback_k8s.sh "$NAMESPACE"'
        }
      }
      echo 'Pipeline failed; deployment rollback was attempted when applicable.'
    }
  }
}
