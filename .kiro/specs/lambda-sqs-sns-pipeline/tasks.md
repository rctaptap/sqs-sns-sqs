# Plan de Implementación: lambda-sqs-sns-pipeline

## Overview

Implementación incremental de la arquitectura orientada a eventos en AWS usando CloudFormation. El flujo es: `Lambda_Trigger → Source_Queue (SQS) → Lambda_Processor (ESM) → SNS_Topic → Destination_Queue (SQS)`. Se implementa en Python 3.12 con tests usando pytest + hypothesis.

## Tasks

- [x] 1. Estructura del proyecto y configuración de tests
  - Crear la estructura de directorios: `src/` para el código Lambda y `tests/` para los tests
  - Crear `src/trigger.py` y `src/processor.py` como módulos vacíos con el handler stub
  - Crear `tests/conftest.py` con fixtures compartidos (mock de boto3 clients)
  - Crear `requirements-dev.txt` con `pytest`, `hypothesis`, `boto3`, `pytest-mock`
  - _Requirements: 2.1, 5.4_

- [x] 2. Implementar Lambda_Trigger
  - [x] 2.1 Implementar `src/trigger.py`
    - Leer `SOURCE_QUEUE_URL` desde variables de entorno
    - Construir el mensaje JSON con campos `source`, `timestamp` (ISO 8601) y `payload`
    - Enviar el mensaje a SQS con `boto3` y retornar `{"statusCode": 200, "body": {"messageId": ..., "message": "Message sent successfully"}}`
    - Capturar cualquier excepción y retornar `{"statusCode": 500, "body": {"error": str(e)}}`
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6_

  - [x] 2.2 Escribir property test: Property 1 — mensaje contiene campos obligatorios válidos
    - **Property 1: Mensaje enviado contiene campos obligatorios válidos**
    - Usar `@given(st.none())` con `@settings(max_examples=100)`
    - Mockear `sqs.send_message`, invocar `handler`, capturar el body enviado
    - Verificar que `json.loads(body)["source"] == "lambda-trigger"`
    - Verificar que `"timestamp"` es parseable como ISO 8601
    - **Validates: Requirements 2.2, 2.3, 2.4**

  - [x] 2.3 Escribir property test: Property 2 — respuesta exitosa contiene el MessageId
    - **Property 2: Respuesta exitosa contiene el MessageId de SQS**
    - Usar `@given(st.text(min_size=1))` con `@settings(max_examples=100)`
    - Mockear `sqs.send_message` para retornar `{"MessageId": message_id}`
    - Verificar que `response["statusCode"] == 200` y `response["body"]["messageId"] == message_id`
    - **Validates: Requirements 2.6**

  - [x] 2.4 Escribir unit tests para Lambda_Trigger
    - Test: cuando SQS lanza excepción, la respuesta tiene `statusCode=500` y campo `error` en el body
    - Test: el campo `source` del mensaje enviado es exactamente `"lambda-trigger"`
    - _Requirements: 2.4, 2.5_

- [x] 3. Checkpoint — Verificar Lambda_Trigger
  - Asegurar que todos los tests de Lambda_Trigger pasan. Consultar al usuario si surgen dudas.

- [x] 4. Implementar Lambda_Processor
  - [x] 4.1 Implementar `src/processor.py`
    - Leer `SNS_TOPIC_ARN` desde variables de entorno
    - Iterar sobre `event["Records"]`, extraer `record["body"]` de cada registro
    - Publicar el body directamente a SNS con `sns.publish(TopicArn=..., Message=body)`
    - Propagar cualquier excepción (no capturar silenciosamente) para que el ESM reintente
    - _Requirements: 3.3, 5.2_

  - [x] 4.2 Escribir property test: Property 3 — preservación del contenido del mensaje
    - **Property 3: Lambda_Processor preserva el contenido del mensaje**
    - Usar `@given(st.dictionaries(st.text(), st.text()))` con `@settings(max_examples=100)`
    - Construir evento SQS con `body=json.dumps(message_body)`
    - Mockear `sns.publish`, invocar `handler`
    - Verificar que el `Message` publicado a SNS es exactamente `json.dumps(message_body)`
    - **Validates: Requirements 3.3, 5.2**

  - [x] 4.3 Escribir unit tests para Lambda_Processor
    - Test: si `sns.publish` lanza excepción, la excepción se propaga (no se captura)
    - Test: el handler procesa correctamente un evento SQS con múltiples registros
    - _Requirements: 3.3, 3.5_

- [x] 5. Checkpoint — Verificar Lambda_Processor
  - Asegurar que todos los tests de Lambda_Processor pasan. Consultar al usuario si surgen dudas.

- [x] 6. Crear el template CloudFormation
  - [x] 6.1 Crear `template.yaml` con los recursos base
    - Definir `SourceDLQ` y `DestinationDLQ` como `AWS::SQS::Queue` estándar
    - Definir `SourceQueue` con `RedrivePolicy` (`maxReceiveCount: 3`, `deadLetterTargetArn: !GetAtt SourceDLQ.Arn`) y `VisibilityTimeout: 30`
    - Definir `DestinationQueue` con `RedrivePolicy` (`maxReceiveCount: 3`, `deadLetterTargetArn: !GetAtt DestinationDLQ.Arn`)
    - Definir `SnsTopic` como `AWS::SNS::Topic`
    - _Requirements: 1.1, 3.1, 3.4, 4.4, 4.5_

  - [x] 6.2 Agregar IAM Roles y funciones Lambda al template
    - Definir `LambdaTriggerRole` con política inline: únicamente `sqs:SendMessage` sobre `SourceQueue`
    - Definir `LambdaProcessorRole` con política inline: `sqs:ReceiveMessage`, `sqs:DeleteMessage`, `sqs:GetQueueAttributes` sobre `SourceQueue`; `sns:Publish` sobre `SnsTopic`
    - Definir `LambdaTrigger` (`AWS::Lambda::Function`, runtime `python3.12`, handler `trigger.handler`, env var `SOURCE_QUEUE_URL`)
    - Definir `LambdaProcessor` (`AWS::Lambda::Function`, runtime `python3.12`, handler `processor.handler`, env var `SNS_TOPIC_ARN`)
    - _Requirements: 2.1, 2.7, 5.4, 5.5_

  - [x] 6.3 Agregar suscripción SNS, QueuePolicy y EventSourceMapping al template
    - Definir `SnsSubscription` (`AWS::SNS::Subscription`, protocolo `sqs`, endpoint `DestinationQueue ARN`, `RawMessageDelivery: false`)
    - Definir `DestinationQueuePolicy` (`AWS::SQS::QueuePolicy`) que permita `sqs:SendMessage` desde `SnsTopic`
    - Definir `LambdaProcessorESM` (`AWS::Lambda::EventSourceMapping`, `EventSourceArn: SourceQueue`, `BatchSize: 1`, `Enabled: true`)
    - _Requirements: 1.1, 3.2, 4.1, 4.3_

  - [x] 6.4 Agregar Outputs al template
    - Exportar `SourceQueueUrl`, `SourceQueueArn`, `SnsTopicArn`, `DestinationQueueUrl`, `DestinationQueueArn`
    - _Requirements: 1.2_

  - [x] 6.5 Escribir unit tests de validación estructural del template CloudFormation
    - Parsear `template.yaml` con `yaml.safe_load` y verificar la presencia de todos los tipos de recursos requeridos: `AWS::Lambda::Function` (×2), `AWS::SQS::Queue` (×4), `AWS::SNS::Topic`, `AWS::SNS::Subscription`, `AWS::Lambda::EventSourceMapping`
    - Verificar que los Outputs incluyen: `SourceQueueUrl`, `SourceQueueArn`, `SnsTopicArn`, `DestinationQueueUrl`, `DestinationQueueArn`
    - Verificar que `LambdaTrigger` tiene `Runtime: python3.12` y `Environment.Variables.SOURCE_QUEUE_URL`
    - Verificar que `LambdaProcessor` tiene `Environment.Variables.SNS_TOPIC_ARN`
    - Verificar que el IAM Role de `LambdaTrigger` contiene únicamente `sqs:SendMessage`
    - Verificar que `SourceQueue` y `DestinationQueue` no tienen `FifoQueue: true`
    - Verificar que `SourceQueue` y `DestinationQueue` tienen `RedrivePolicy` con `maxReceiveCount: 3`
    - Verificar que la `QueuePolicy` de `DestinationQueue` permite `sqs:SendMessage` desde el SNS_Topic
    - Verificar que la `SNS::Subscription` tiene `Protocol: sqs`
    - _Requirements: 1.1, 1.2, 2.1, 2.7, 3.1, 3.2, 3.4, 4.1, 4.3, 4.4, 4.5, 5.4_

- [x] 7. Checkpoint final — Verificar todos los tests
  - Asegurar que todos los tests pasan (`pytest tests/ -v`). Consultar al usuario si surgen dudas.

## Notes

- Las tareas marcadas con `*` son opcionales y pueden omitirse para un MVP más rápido
- Cada tarea referencia los requerimientos específicos para trazabilidad
- Los property tests usan `hypothesis` con `@settings(max_examples=100)`
- El `BatchSize=1` en el ESM simplifica el manejo de errores en Lambda_Processor
- CloudFormation garantiza la inyección de variables de entorno en tiempo de despliegue
