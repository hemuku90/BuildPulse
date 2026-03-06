FROM jenkins/jenkins:lts-jdk17

# Skip the setup wizard
ENV JAVA_OPTS="-Djenkins.install.runSetupWizard=false"
ENV CASC_JENKINS_CONFIG=/var/jenkins_home/casc.yaml

# Install plugins
COPY plugins.txt /usr/share/jenkins/ref/plugins.txt
RUN jenkins-plugin-cli --plugin-file /usr/share/jenkins/ref/plugins.txt

# Copy Configuration-as-Code
COPY config/casc.yaml /var/jenkins_home/casc.yaml

# Copy seed job pipeline
COPY jobs/ /var/jenkins_home/jobs-init/
