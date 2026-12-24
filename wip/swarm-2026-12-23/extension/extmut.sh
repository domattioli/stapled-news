rm -rf $S/F/extm; mkdir $S/F/extm; cp -r extension $S/F/extm/; cd $S/F/extm; f=extension/content.js; cp $f $S/F/content.bak
m(){ python3 - "$1" "$2" <<'P'
import sys
p='extension/content.js'; s=open(p).read(); assert s.count(sys.argv[1])>=1,sys.argv[1]; open(p,'w').write(s.replace(sys.argv[1],sys.argv[2],1))
P
node --test --test-reporter=dot extension/test/content.test.js >$S/F/o.txt 2>&1 && echo "SURVIVED $1" || echo "killed $1"; cp $S/F/content.bak $f; }
m "if (!hidden.has(element)) element.removeAttribute(HIDDEN);" ""
m "characterData: true," ""
m "childList: true," ""
m "|| !badge.classList.contains(BADGE)" ""
m ".length >= MIN_LENGTH" ".length >= 0"
