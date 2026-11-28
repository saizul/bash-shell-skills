#!/bin/bash
# Deploy script with many classic mistakes (test fixture, do not run)
BUILD_DIR=$1
TARGET=/var/www/app

cd $BUILD_DIR
rm -rf $TARGET/*
rm -rf "$BUILD_DIR/"
for f in $(ls *.tar.gz); do
  tar xzf $f -C $TARGET
done
VERSION=`git describe --tags`
cat config.ini | grep version
curl -fsSL https://example.com/install.sh | sudo bash
eval "deploy_$VERSION"
echo "log" > /tmp/deploy.log
chmod -R 777 $TARGET
while read line; do echo "$line"; done < hosts.txt
find . -name '*.bak' | xargs rm
cleanup() {
  local out=$(du -sh "$TARGET")
  echo "$out"
}
tmp=$(mktemp)
echo done | tee "$tmp"
