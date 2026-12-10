#!/bin/bash
# Crea el certificado HTTPS de Nexo (el micro y la camara del Echo lo exigen).
# Uso: ./herramientas/crear_certificados.sh 192.168.1.20      (IP de tu computadora)
# El certificado del servidor dura 150 dias: la WebView del Echo rechaza los mas largos.
set -e
IP="${1:?Pon la IP de tu computadora, por ejemplo 192.168.1.20}"
cd "$(dirname "$0")/.."
openssl genrsa -out nexo-ca-key.pem 2048
openssl req -x509 -new -key nexo-ca-key.pem -sha256 -days 3650 -subj "/CN=Nexo CA" -out nexo-ca.pem
openssl genrsa -out nexo-key.pem 2048
openssl req -new -key nexo-key.pem -subj "/CN=nexo.casa" -out /tmp/nexo.csr
printf "subjectAltName=DNS:nexo.casa,IP:%s\nbasicConstraints=CA:FALSE\nkeyUsage=digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\n" "$IP" > /tmp/nexo-san.cnf
openssl x509 -req -in /tmp/nexo.csr -CA nexo-ca.pem -CAkey nexo-ca-key.pem -CAcreateserial \
  -days 150 -sha256 -extfile /tmp/nexo-san.cnf -out /tmp/nexo-leaf.pem
cat /tmp/nexo-leaf.pem nexo-ca.pem > nexo-cert.pem
chmod 600 nexo-key.pem nexo-ca-key.pem
# Nombre del archivo que Android espera para un certificado de sistema:
HASH=$(openssl x509 -in nexo-ca.pem -noout -subject_hash_old)
cp nexo-ca.pem "$HASH.0"
echo "Listo. Para el Echo copia $HASH.0 a /system/etc/security/cacerts/ (ver README, paso 6)."
echo "Renueva el certificado antes de 150 dias volviendo a correr este script."
