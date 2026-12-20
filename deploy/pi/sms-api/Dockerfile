FROM python:3.12-alpine

WORKDIR /app
COPY sms_api.py /app/sms_api.py
RUN addgroup -S smsapi && adduser -S -G smsapi smsapi
USER smsapi

EXPOSE 8090
ENTRYPOINT ["python3", "-u", "/app/sms_api.py"]
