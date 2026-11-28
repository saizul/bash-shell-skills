#!/bin/sh
# POSIX sh script that uses bashisms (test fixture)
set -eu
if [[ -n "$1" ]]; then
  echo -e "arg: $1"
fi
function greet() {
  local name=$1
  echo "hi ${name^^}"
}
files=(a b c)
source ./lib.sh
[ "$x" == "y" ] && echo same
cat <<< "here"
ls &> /dev/null
echo {1..3}
read -p "Continue? " ans
n=$RANDOM
diff <(sort a) <(sort b)
let n=n+1
first=${name:0:1}
s=${s//a/b}
x+=more
trap 'echo fail' ERR
sed -i 's/a/b/' file.txt
d=$(date -d yesterday +%F)
grep -P '\d+' file.txt
path=$(readlink -f "$0")
