# iptables (nft and legacy) come with the docker:dind image; nothing is downloaded while building.
FROM docker:29.10.2-dind
COPY guard.sh /usr/local/bin/olymphost-guard
RUN chmod 755 /usr/local/bin/olymphost-guard
ENTRYPOINT ["/usr/local/bin/olymphost-guard"]
